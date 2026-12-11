import json
import re
import shutil
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from cutline.config import STATIC, Settings
from cutline.jobs import JobStore, Worker
from cutline.models import EditOptions, Tone

EXTENSIONS = {".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi"}
DEMO_NAME = "Alpine Descent.mp4"
ARTIFACTS = {
    "edit.mp4": ("video/mp4", "Cutline-edit.mp4"),
    "captions.srt": ("application/x-subrip", "Cutline-captions.srt"),
    "plan.json": ("application/json", "Cutline-edit-plan.json"),
    "analysis.json": ("application/json", "Cutline-analysis.json"),
    "agentic-report.json": ("application/json", "Cutline-agentic-report.json"),
}


def serialize(row) -> dict:
    return {
        "id": row["id"],
        "name": row["name"],
        "sample": bool(row["sample"]),
        "created_at": row["created_at"],
        "options": json.loads(row["options"]),
        "status": row["status"],
        "stage": row["stage"],
        "percent": row["percent"],
        "error": row["error"],
        "metrics": json.loads(row["metrics"]) if row["metrics"] else None,
    }


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    store = JobStore(settings.data_dir)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        store.initialize()
        worker = Worker(store, settings)
        app.state.worker = worker
        worker.thread.start()
        try:
            yield
        finally:
            worker.shutdown()

    app = FastAPI(title="Cutline Studio", version="0.1.0", lifespan=lifespan)
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.middleware("http")
    async def upload_limit(request: Request, call_next):
        if request.method == "POST" and request.url.path == "/api/jobs":
            origin = request.headers.get("origin")
            if origin and origin != f"{request.url.scheme}://{request.url.netloc}":
                return JSONResponse({"detail": "The upload must come from this workspace."}, 403)
            raw_length = request.headers.get("content-length", "")
            if not raw_length.isdecimal():
                return JSONResponse({"detail": "A content length is required for uploads."}, 411)
            if int(raw_length) > settings.max_upload_mb * 1024**2 + 65536:
                return JSONResponse(
                    {"detail": f"Files must be {settings.max_upload_mb} MB or smaller."}, 413
                )
        return await call_next(request)

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(STATIC / "index.html")

    @app.get("/api/status")
    def status():
        return {
            "ffmpeg": bool(shutil.which("ffmpeg") and shutil.which("ffprobe")),
            "planner": "llm" if settings.llm_base_url else "local",
            "model": settings.llm_model if settings.llm_base_url else None,
            "agentic_enabled": settings.agentic_enabled,
            "agentic_mode": settings.agentic_mode if settings.agentic_enabled else None,
            "agentic_max_iterations": settings.agentic_max_iterations,
            "max_upload_mb": settings.max_upload_mb,
            "max_video_seconds": settings.max_video_seconds,
        }

    @app.get("/api/jobs")
    def recent_jobs():
        return [serialize(row) for row in store.recent()]

    @app.post("/api/jobs", status_code=202)
    def submit_job(
        request: Request,
        video: Annotated[UploadFile | None, File()] = None,
        sample: Annotated[bool, Form()] = False,
        duration: Annotated[int, Form()] = 15,
        aspect: Annotated[Literal["landscape", "portrait", "square"], Form()] = "landscape",
        tone: Annotated[Tone, Form()] = "cinematic",
        captions: Annotated[bool, Form()] = True,
        music: Annotated[bool, Form()] = True,
    ):
        if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
            raise HTTPException(503, "Install FFmpeg and FFprobe before processing video.")
        if sample == (video is not None):
            raise HTTPException(422, "Choose an upload or the sample video.")
        if duration not in (15, 30, 60):
            raise HTTPException(422, "Choose a target duration of 15, 30, or 60 seconds.")
        options = EditOptions(
            duration=duration, aspect=aspect, tone=tone, captions=captions, music=music
        )
        name, source = DEMO_NAME, "demo"
        if video is not None:
            name = (video.filename or "").replace("\\", "/").rsplit("/", 1)[-1][:180]
            extension = Path(name).suffix.lower()
            if extension not in EXTENSIONS:
                raise HTTPException(415, "Supported formats are MP4, MOV, M4V, WebM, MKV, and AVI.")
            if not video.size:
                raise HTTPException(422, "The upload is empty.")
            if video.size > settings.max_upload_mb * 1024**2:
                raise HTTPException(413, f"Files must be {settings.max_upload_mb} MB or smaller.")
            source = f"source{extension}"
        identifier, directory = store.allocate()
        try:
            if video is not None:
                with (directory / source).open("wb") as destination:
                    shutil.copyfileobj(video.file, destination, length=1024**2)
            store.create(identifier, name, source, options, sample)
        except Exception:
            (directory / source).unlink(missing_ok=True)
            directory.rmdir()
            raise
        request.app.state.worker.ready.set()
        return serialize(store.get(identifier))

    def get_job(job_id: UUID):
        row = store.get(job_id.hex)
        if row is None:
            raise HTTPException(404, "Edit job not found.")
        return row

    @app.get("/api/jobs/{job_id}")
    def job_status(job_id: UUID):
        return serialize(get_job(job_id))

    @app.get("/api/jobs/{job_id}/files/{name}")
    def artifact(job_id: UUID, name: str, download: bool = False):
        row = get_job(job_id)
        if row["status"] != "completed":
            raise HTTPException(409, "Files are available after rendering completes.")
        if name in ARTIFACTS:
            media_type, filename = ARTIFACTS[name]
        elif name == "source" and not row["sample"]:
            return FileResponse(store.folder(job_id.hex) / row["source"])
        elif re.fullmatch(r"scene-\d{3,4}\.jpg", name):
            media_type, filename = "image/jpeg", name
        else:
            raise HTTPException(404, "Artifact not found.")
        path = store.folder(job_id.hex) / name
        if not path.is_file():
            raise HTTPException(404, "Artifact not found.")
        return FileResponse(path, media_type=media_type, filename=filename if download else None)

    return app


app = create_app()
