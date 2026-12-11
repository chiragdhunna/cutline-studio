import json
import time
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from cutline.analysis import transcribe
from cutline.api import create_app
from cutline.config import DEMO, Settings
from cutline.jobs import JobStore, run_job
from cutline.media import extract_audio, ffmpeg, probe
from cutline.models import EditOptions


def wait_for_job(client, identifier):
    deadline = time.monotonic() + 75
    while time.monotonic() < deadline:
        response = client.get(f"/api/jobs/{identifier}")
        assert response.status_code == 200
        body = response.json()
        if body["status"] in ("completed", "failed"):
            return body
        time.sleep(0.2)
    pytest.fail("Worker did not produce a terminal state")


def test_demo_api_renders_playable_export_and_artifacts(tmp_path):
    settings = Settings(data_dir=tmp_path)
    with TestClient(create_app(settings)) as client:
        result = client.post("/api/jobs", data={"sample": "true", "duration": "15"})
        assert result.status_code == 202, result.text
        identifier = result.json()["id"]
        job = wait_for_job(client, identifier)
        assert job["status"] == "completed", job
        assert job["metrics"]["planner"] == "local"
        assert job["metrics"]["transcription"] == "demo-reference"
        assert set(job["metrics"]["stage_seconds"]) >= {"scenes", "audio", "planning", "rendering"}
        url = f"/api/jobs/{identifier}/files"
        plan = client.get(f"{url}/plan.json").json()
        analysis = client.get(f"{url}/analysis.json").json()
        assert len(analysis["scenes"]) == 4
        assert len(analysis["audio"]["waveform"]) == 96
        assert client.get(f"{url}/scene-001.jpg").headers["content-type"] == "image/jpeg"
        assert "-->" in client.get(f"{url}/captions.srt").text
        assert client.get(f"{url}/edit.mp4", headers={"Range": "bytes=0-47"}).status_code == 206
        download = client.get(f"{url}/edit.mp4?download=true")
        assert "Cutline-edit.mp4" in download.headers["content-disposition"]
        assert download.content[4:8] == b"ftyp"
        output = probe(tmp_path / identifier / "edit.mp4")
        assert abs(output.duration - plan["duration"]) < 0.12
        assert (output.width, output.height, output.has_audio) == (960, 540, True)
        assert client.get("/api/jobs").json()[0]["id"] == identifier


def test_silent_portrait_render_with_no_caption_or_music(tmp_path):
    source = tmp_path / "silent.mp4"
    ffmpeg(
        "-f", "lavfi", "-i", "testsrc2=s=320x180:r=24", "-t", "2.5", "-c:v", "libx264", str(source)
    )
    options = EditOptions(aspect="portrait", captions=False, music=False)
    metrics = run_job(source, tmp_path, options, Settings(), False, lambda *_: None)
    assert metrics["transcription"] == "silent"
    assert (tmp_path / "captions.srt").read_text() == ""
    assert json.loads((tmp_path / "plan.json").read_text())["music_id"] == "none"
    output = probe(tmp_path / "edit.mp4")
    assert (output.width, output.height) == (540, 960)
    assert abs(output.duration - 2.5) < 0.12


def test_bad_inputs_fail_usefully_and_do_not_block_worker(tmp_path):
    with TestClient(create_app(Settings(data_dir=tmp_path, max_upload_mb=1))) as client:
        assert client.post("/api/jobs", data={"sample": "false"}).status_code == 422
        assert (
            client.post("/api/jobs", data={"sample": "true", "duration": "12"}).status_code == 422
        )
        assert client.post("/api/jobs", files={"video": ("x.html", b"x")}).status_code == 415
        assert client.post("/api/jobs", files={"video": ("x.mp4", b"")}).status_code == 422
        assert (
            client.post("/api/jobs", files={"video": ("x.mp4", bytes(2 * 1024**2))}).status_code
            == 413
        )
        assert (
            client.post(
                "/api/jobs", data={"sample": "true"}, headers={"Origin": "https://another.test"}
            ).status_code
            == 403
        )
        result = client.post("/api/jobs", files={"video": ("broken.mp4", b"not a movie")})
        assert result.status_code == 202
        job = wait_for_job(client, result.json()["id"])
        assert job["status"] == "failed"
        assert "Could not read a video track" in job["error"]
        assert client.get(f"/api/jobs/{job['id']}/files/edit.mp4").status_code == 409


def test_worker_resumes_an_interrupted_job(tmp_path):
    store = JobStore(tmp_path)
    store.initialize()
    identifier, _ = store.allocate()
    store.create(identifier, "a.mp4", "demo", EditOptions(), True)
    assert store.claim()["status"] == "running"
    assert store.claim() is None
    store.initialize()
    assert store.claim()["id"] == identifier


@pytest.mark.whisper
def test_real_whisper_tracks_narration(tmp_path):
    media = probe(DEMO / "alpine-descent.mp4")
    audio = tmp_path / "speech.wav"
    extract_audio(DEMO / "alpine-descent.mp4", audio, media.duration)
    speech = transcribe(audio, media, replace(Settings.from_env(), whisper_model="base"))
    text = " ".join(segment.text for segment in speech).lower()
    assert "sunrise" in text and "valley" in text, text
    assert all(0 <= word.start < word.end <= 28 for segment in speech for word in segment.words)


@pytest.mark.llm
def test_real_uploaded_video_with_whisper_and_llm(tmp_path):
    settings = replace(Settings.from_env(), data_dir=tmp_path)
    assert settings.llm_base_url, "Configure an LLM endpoint before running this test."
    with (
        TestClient(create_app(settings)) as client,
        (DEMO / "alpine-descent.mp4").open("rb") as file,
    ):
        response = client.post(
            "/api/jobs",
            files={"video": ("ride.mp4", file, "video/mp4")},
            data={"duration": "15", "aspect": "square", "tone": "cinematic"},
        )
        assert response.status_code == 202, response.text
        identifier = response.json()["id"]
        job = wait_for_job(client, identifier)
        assert job["status"] == "completed", job
        base = f"/api/jobs/{identifier}/files"
        plan = client.get(f"{base}/plan.json").json()
        assert job["metrics"]["transcription"] == "whisper", job
        assert plan["planner"] == "llm", plan
        assert plan["model"] == settings.llm_model
        assert plan["captions"]
        output = probe(tmp_path / identifier / "edit.mp4")
        assert (output.width, output.height, output.has_audio) == (720, 720, True)
        assert abs(output.duration - plan["duration"]) < 0.12
        assert client.get(f"{base}/source", headers={"Range": "bytes=0-47"}).status_code == 206
