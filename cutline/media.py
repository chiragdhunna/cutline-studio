import json
import math
import subprocess
from pathlib import Path

from cutline.models import MediaInfo

INPUT_PROTOCOLS = ("-protocol_whitelist", "file,pipe")
INPUT_FORMATS = ("-format_whitelist", "mov,matroska,webm,avi,mpegts,flv,mpeg,asf,ogg")


class MediaError(Exception):
    """A media error safe to display in the workspace."""


def ffmpeg(*args: str, cwd: Path | None = None, timeout: int = 480) -> None:
    command = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-nostdin",
        "-y",
        "-filter_threads",
        "2",
        "-filter_complex_threads",
        "2",
        *args,
    ]
    subprocess.run(command, cwd=cwd, capture_output=True, check=True, timeout=timeout)


def probe(path: Path, *, limit: float = 600) -> MediaInfo:
    command = [
        "ffprobe",
        "-v",
        "error",
        *INPUT_PROTOCOLS,
        *INPUT_FORMATS,
        "-show_streams",
        "-show_format",
        "-of",
        "json",
        str(path),
    ]
    try:
        result = subprocess.run(command, capture_output=True, check=True, timeout=25)
        data = json.loads(result.stdout)
        video = next(
            row
            for row in data["streams"]
            if row["codec_type"] == "video" and not row.get("disposition", {}).get("attached_pic")
        )
        duration = float(video.get("duration") or data["format"]["duration"])
        width, height = int(video["width"]), int(video["height"])
        if not math.isfinite(duration) or duration < 0.04 or min(width, height) < 16:
            raise ValueError("Invalid dimensions or duration")
    except (subprocess.SubprocessError, ValueError, KeyError, StopIteration) as exc:
        raise MediaError(
            "Could not read a video track. Try a valid MP4, MOV, WebM, or MKV."
        ) from exc
    if duration > limit:
        raise MediaError(f"The video exceeds the {limit:g}-second input limit.")
    if width * height > 4096 * 2160:
        raise MediaError("Video exceeds the supported pixel count. Try a 4K or smaller source.")
    matrix = next((row for row in video.get("side_data_list", []) if "rotation" in row), {})
    if abs(int(matrix.get("rotation", 0))) % 180 == 90:
        width, height = height, width
    return MediaInfo(
        duration=round(duration, 3),
        width=width,
        height=height,
        has_audio=any(stream.get("codec_type") == "audio" for stream in data["streams"]),
    )


def extract_audio(source: Path, destination: Path, duration: float) -> None:
    ffmpeg(
        *INPUT_PROTOCOLS,
        *INPUT_FORMATS,
        "-i",
        str(source),
        "-map",
        "0:a:0",
        "-t",
        str(duration),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "16000",
        "-c:a",
        "pcm_s16le",
        str(destination),
    )
