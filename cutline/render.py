import subprocess
from pathlib import Path

from cutline.media import INPUT_FORMATS, INPUT_PROTOCOLS, ffmpeg
from cutline.models import Caption, EditOptions, EditPlan, MediaInfo
from cutline.music import synthesize

DIMENSIONS = {"landscape": (960, 540), "portrait": (540, 960), "square": (720, 720)}


def _stamp(seconds: float) -> str:
    minutes, rest = divmod(round(seconds * 1000), 60000)
    hours, minutes = divmod(minutes, 60)
    whole, ms = divmod(rest, 1000)
    return f"{hours:02}:{minutes:02}:{whole:02},{ms:03}"


def write_subtitles(captions: list[Caption], destination: Path) -> None:
    blocks = []
    for number, cue in enumerate(captions, 1):
        text = " ".join(cue.text.split()).translate(str.maketrans("<>{}\\", "‹›｛｝∖"))
        blocks.append(f"{number}\n{_stamp(cue.start)} --> {_stamp(cue.end)}\n{text}\n")
    destination.write_text("\n".join(blocks), encoding="utf-8")


def render(
    source: Path,
    directory: Path,
    media: MediaInfo,
    options: EditOptions,
    plan: EditPlan,
) -> None:
    width, height = DIMENSIONS[options.aspect]
    video_filter = (
        f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},"
        "setsar=1,fps=30,tpad=stop_mode=clone:stop_duration=0.15,format=yuv420p"
    )
    part_names = []
    try:
        for number, clip in enumerate(plan.clips):
            name = f"part-{number:02d}.mkv"
            part_names.append(name)
            length = max(1, round(clip.output_end * 30) - round(clip.output_start * 30)) / 30
            audio_input = (
                [] if media.has_audio else ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
            )
            ffmpeg(
                "-ss",
                str(clip.source_start),
                *INPUT_PROTOCOLS,
                *INPUT_FORMATS,
                "-i",
                str(source),
                *audio_input,
                "-map",
                "0:V:0",
                "-map",
                "0:a:0" if media.has_audio else "1:a:0",
                "-vf",
                video_filter,
                "-af",
                "aresample=async=1:first_pts=0,apad",
                "-t",
                f"{length:.6f}",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "19",
                "-threads",
                "2",
                "-c:a",
                "pcm_s16le",
                "-ac",
                "2",
                "-ar",
                "48000",
                name,
                cwd=directory,
            )
        manifest = "".join(f"file {name}\n" for name in part_names)
        (directory / "parts.txt").write_text(manifest, encoding="ascii")
        write_subtitles(plan.captions, directory / "captions.srt")
        base = ["-f", "concat", "-safe", "1", "-i", "parts.txt"]
        if plan.music_id != "none":
            synthesize(plan.music_id, plan.duration + 0.15, directory / "music.wav")
            base += [
                "-i",
                "music.wav",
                "-filter_complex",
                "[0:a]asplit=2[voice][key];[1:a]aformat=sample_rates=48000:channel_layouts=stereo,"
                "volume=0.85[bed];[bed][key]sidechaincompress=threshold=0.035:ratio=8:"
                "attack=18:release=280[ducked];[voice][ducked]amix=inputs=2:duration=first:"
                "normalize=0,alimiter=limit=0.95[a]",
                "-map",
                "0:v",
                "-map",
                "[a]",
            ]
        else:
            base += ["-map", "0:v", "-map", "0:a"]
        if plan.captions:
            base += [
                "-vf",
                "subtitles=captions.srt:force_style='FontName=DejaVu Sans,FontSize=19,"
                "Alignment=2,MarginV=19,Bold=1,Outline=2,Shadow=1'",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "20",
                "-threads",
                "2",
            ]
        else:
            base += ["-c:v", "copy"]
        ffmpeg(
            *base,
            "-c:a",
            "aac",
            "-b:a",
            "160k",
            "-map_metadata",
            "-1",
            "-map_chapters",
            "-1",
            "-movflags",
            "+faststart",
            "finished.mp4",
            cwd=directory,
        )
        (directory / "finished.mp4").replace(directory / "edit.mp4")
    finally:
        for name in [*part_names, "parts.txt", "music.wav", "finished.mp4"]:
            (directory / name).unlink(missing_ok=True)


def diagnostic(exc: subprocess.CalledProcessError) -> str:
    stderr = (exc.stderr or b"").decode("utf-8", errors="replace")
    return stderr[-1600:].strip()
