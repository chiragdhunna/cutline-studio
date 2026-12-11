import json
import logging
import sqlite3
import subprocess
import threading
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from cutline.agent import AgenticOrchestrator
from cutline.analysis import analyze
from cutline.config import DEMO, Settings
from cutline.media import MediaError
from cutline.models import EditOptions
from cutline.planner import plan_edit
from cutline.rag import RagStore
from cutline.render import diagnostic, render

LOGGER = logging.getLogger(__name__)


class JobStore:
    def __init__(self, root: Path):
        self.root = root
        self.database = root / "jobs.sqlite3"

    def connect(self):
        connection = sqlite3.connect(self.database, timeout=10)
        connection.row_factory = sqlite3.Row
        return closing(connection)

    def initialize(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        with self.connect() as connection, connection:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute("""
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY, name TEXT NOT NULL, source TEXT NOT NULL,
                    options TEXT NOT NULL, sample INTEGER NOT NULL, created_at TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'queued', stage TEXT NOT NULL DEFAULT 'queued',
                    percent INTEGER NOT NULL DEFAULT 0, error TEXT, metrics TEXT
                )
            """)
            connection.execute("""
                UPDATE jobs SET status='queued', stage='queued', percent=0
                WHERE status='running'
            """)

    def folder(self, identifier: str) -> Path:
        return self.root / identifier

    def allocate(self) -> tuple[str, Path]:
        identifier = uuid4().hex
        path = self.folder(identifier)
        path.mkdir()
        return identifier, path

    def create(self, identifier: str, name: str, source: str, options: EditOptions, sample: bool):
        with self.connect() as connection, connection:
            connection.execute(
                "INSERT INTO jobs(id, name, source, options, sample, created_at) "
                "VALUES(?,?,?,?,?,?)",
                (
                    identifier,
                    name,
                    source,
                    options.model_dump_json(),
                    sample,
                    datetime.now(UTC).isoformat(timespec="milliseconds"),
                ),
            )

    def get(self, identifier: str):
        with self.connect() as connection:
            return connection.execute("SELECT * FROM jobs WHERE id=?", (identifier,)).fetchone()

    def recent(self):
        with self.connect() as connection:
            return connection.execute(
                "SELECT * FROM jobs ORDER BY created_at DESC LIMIT 20"
            ).fetchall()

    def claim(self):
        with self.connect() as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            return connection.execute("""
                UPDATE jobs SET status='running', stage='probe', percent=5
                WHERE id=(
                    SELECT id FROM jobs WHERE status='queued' ORDER BY created_at, rowid LIMIT 1
                )
                RETURNING *
            """).fetchone()

    def update(self, identifier: str, stage: str, percent: int):
        with self.connect() as connection, connection:
            connection.execute(
                "UPDATE jobs SET stage=?, percent=? WHERE id=?", (stage, percent, identifier)
            )

    def finish(self, identifier: str, error: str | None, metrics: dict):
        status = "failed" if error else "completed"
        with self.connect() as connection, connection:
            connection.execute(
                "UPDATE jobs SET status=?, stage=?, percent=100, error=?, metrics=? WHERE id=?",
                (status, status, error, json.dumps(metrics), identifier),
            )


def run_job(
    source: Path,
    directory: Path,
    options: EditOptions,
    settings: Settings,
    sample: bool,
    progress: Callable[[str, int], None],
) -> dict:
    analysis = analyze(source, directory, settings, sample=sample, progress=progress)
    progress("planning", 70)
    rag_store = RagStore(settings.data_dir, settings)
    rag_store.initialize()
    agent_report = {
        "enabled": False,
        "mode": None,
        "attempts": [],
    }
    if settings.agentic_enabled:
        orchestrator = AgenticOrchestrator(settings, rag_store=rag_store)
        result = orchestrator.run(analysis, options, directory.name)
        plan = result.plan
        agent_report = result.report
        (directory / "agentic-report.json").write_text(
            json.dumps(agent_report, indent=2),
            encoding="utf-8",
        )
    else:
        plan = plan_edit(
            analysis,
            options,
            settings,
            rag_store=rag_store,
            job_id=directory.name,
        )
    (directory / "analysis.json").write_text(analysis.model_dump_json(indent=2), encoding="utf-8")
    (directory / "plan.json").write_text(plan.model_dump_json(indent=2), encoding="utf-8")
    progress("rendering", 85)
    render(source, directory, analysis.media, options, plan)
    rag_store.index_memory(directory.name, options, plan)
    return {
        "planner": plan.planner,
        "model": plan.model,
        "clips": len(plan.clips),
        "captions": len(plan.captions),
        "output_seconds": plan.duration,
        "transcription": analysis.transcription_source,
        "agentic": {
            "enabled": bool(agent_report.get("enabled")),
            "mode": agent_report.get("mode"),
            "attempts": len(agent_report.get("attempts", [])),
            "final_passed": agent_report.get("final_passed"),
            "final_quality": agent_report.get("final_quality", {}).get("overall"),
        },
    }


class Worker:
    def __init__(self, store: JobStore, settings: Settings):
        self.store, self.settings = store, settings
        self.ready = threading.Event()
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.loop, name="cutline-worker", daemon=True)

    def loop(self):
        while not self.stop.is_set():
            self.ready.clear()
            row = self.store.claim()
            if row is None:
                self.ready.wait(1)
                continue
            self.process(row)

    def process(self, row):
        from time import perf_counter

        identifier = row["id"]
        directory = self.store.folder(identifier)
        source = DEMO / "alpine-descent.mp4" if row["sample"] else directory / row["source"]
        stage, started = "probe", perf_counter()
        timings = {}

        def progress(next_stage: str, percent: int):
            nonlocal stage, started
            now = perf_counter()
            timings[stage] = round(now - started, 3)
            stage, started = next_stage, now
            self.store.update(identifier, stage, percent)

        error, metrics = None, {}
        try:
            metrics = run_job(
                source,
                directory,
                EditOptions.model_validate_json(row["options"]),
                self.settings,
                bool(row["sample"]),
                progress,
            )
        except MediaError as exc:
            error = str(exc)
        except FileNotFoundError:
            error = "A source file or FFmpeg executable is missing. Check setup and try again."
        except subprocess.CalledProcessError as exc:
            LOGGER.error("Job %s failed at %s: %s", identifier, stage, diagnostic(exc))
            error = "FFmpeg could not process this video. Check its codecs and local FFmpeg setup."
        except Exception:
            LOGGER.exception("Job %s failed at %s", identifier, stage)
            error = "The edit could not be completed. The local server log has more details."
        timings[stage] = round(perf_counter() - started, 3)
        self.store.finish(identifier, error, {**metrics, "stage_seconds": timings})

    def shutdown(self):
        self.stop.set()
        self.ready.set()
        self.thread.join(timeout=2)
