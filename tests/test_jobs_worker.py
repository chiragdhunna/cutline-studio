import subprocess

from cutline.config import Settings
from cutline.jobs import Worker
from cutline.media import MediaError
from cutline.models import EditOptions


class FakeStore:
    def __init__(self, root):
        self.root = root
        self.updates = []
        self.finished = []

    def folder(self, identifier):
        path = self.root / identifier
        path.mkdir(parents=True, exist_ok=True)
        return path

    def update(self, identifier, stage, percent):
        self.updates.append((identifier, stage, percent))

    def finish(self, identifier, error, metrics):
        self.finished.append((identifier, error, metrics))


def _row(identifier="job-1", *, sample=False):
    return {
        "id": identifier,
        "sample": 1 if sample else 0,
        "source": "source.mp4",
        "options": EditOptions().model_dump_json(),
    }


def test_worker_process_marks_success_and_records_timings(tmp_path, monkeypatch):
    store = FakeStore(tmp_path)
    worker = Worker(store, Settings(data_dir=tmp_path))

    def fake_run_job(source, directory, options, settings, sample, progress):
        assert source.name == "source.mp4"
        progress("planning", 70)
        progress("rendering", 85)
        return {"planner": "local", "clips": 2}

    monkeypatch.setattr("cutline.jobs.run_job", fake_run_job)

    worker.process(_row())

    assert store.updates == [("job-1", "planning", 70), ("job-1", "rendering", 85)]
    identifier, error, metrics = store.finished[0]
    assert identifier == "job-1"
    assert error is None
    assert metrics["planner"] == "local"
    assert "stage_seconds" in metrics
    assert set(metrics["stage_seconds"]) >= {"probe", "planning", "rendering"}


def test_worker_process_maps_media_error_to_user_message(tmp_path, monkeypatch):
    store = FakeStore(tmp_path)
    worker = Worker(store, Settings(data_dir=tmp_path))

    def fake_run_job(*_args, **_kwargs):
        raise MediaError("bad input")

    monkeypatch.setattr("cutline.jobs.run_job", fake_run_job)

    worker.process(_row())

    assert store.finished[0][1] == "bad input"


def test_worker_process_maps_ffmpeg_failure_to_friendly_message(tmp_path, monkeypatch):
    store = FakeStore(tmp_path)
    worker = Worker(store, Settings(data_dir=tmp_path))

    def fake_run_job(*_args, **_kwargs):
        raise subprocess.CalledProcessError(1, ["ffmpeg"], stderr=b"ffmpeg failed")

    monkeypatch.setattr("cutline.jobs.run_job", fake_run_job)

    worker.process(_row())

    assert "FFmpeg could not process this video" in store.finished[0][1]
