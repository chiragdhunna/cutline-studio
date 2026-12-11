import json
from types import SimpleNamespace

import pytest

from cutline.media import MediaError, ffmpeg, probe


def test_ffmpeg_builds_expected_command(monkeypatch, tmp_path):
    calls = []

    def fake_run(command, **kwargs):
        calls.append((command, kwargs))
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr("cutline.media.subprocess.run", fake_run)

    ffmpeg("-i", "input.mp4", "out.mp4", cwd=tmp_path, timeout=12)

    command, kwargs = calls[0]
    assert command[0] == "ffmpeg"
    assert "-hide_banner" in command
    assert "-nostdin" in command
    assert command[-3:] == ["-i", "input.mp4", "out.mp4"]
    assert kwargs["cwd"] == tmp_path
    assert kwargs["timeout"] == 12
    assert kwargs["capture_output"] is True
    assert kwargs["check"] is True


def test_probe_reads_rotated_video_dimensions(monkeypatch, tmp_path):
    payload = {
        "streams": [
            {
                "codec_type": "video",
                "duration": "3.25",
                "width": 1920,
                "height": 1080,
                "side_data_list": [{"rotation": 90}],
            },
            {"codec_type": "audio"},
        ],
        "format": {"duration": "3.25"},
    }

    def fake_run(*_args, **_kwargs):
        return SimpleNamespace(stdout=json.dumps(payload).encode("utf-8"))

    monkeypatch.setattr("cutline.media.subprocess.run", fake_run)

    info = probe(tmp_path / "sample.mp4")

    assert info.duration == 3.25
    assert (info.width, info.height) == (1080, 1920)
    assert info.has_audio is True


def test_probe_raises_media_error_for_invalid_payload(monkeypatch, tmp_path):
    payload = {
        "streams": [{"codec_type": "audio"}],
        "format": {"duration": "2.0"},
    }

    def fake_run(*_args, **_kwargs):
        return SimpleNamespace(stdout=json.dumps(payload).encode("utf-8"))

    monkeypatch.setattr("cutline.media.subprocess.run", fake_run)

    with pytest.raises(MediaError, match="Could not read a video track"):
        probe(tmp_path / "broken.mp4")


def test_probe_rejects_duration_above_limit(monkeypatch, tmp_path):
    payload = {
        "streams": [{"codec_type": "video", "duration": "14", "width": 640, "height": 360}],
        "format": {"duration": "14"},
    }

    def fake_run(*_args, **_kwargs):
        return SimpleNamespace(stdout=json.dumps(payload).encode("utf-8"))

    monkeypatch.setattr("cutline.media.subprocess.run", fake_run)

    with pytest.raises(MediaError, match="exceeds the 10-second input limit"):
        probe(tmp_path / "too-long.mp4", limit=10)
