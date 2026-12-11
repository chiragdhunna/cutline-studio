"""Rebuild the bundled sample from the original generated contact sheet and narration."""

import argparse
import json
import wave
from pathlib import Path
from tempfile import TemporaryDirectory

from cutline.config import DEMO
from cutline.media import ffmpeg

SCRIPT = [
    "The best part of this climb is the moment the road goes quiet.",
    "We left before sunrise, with one bottle and no idea how cold it was.",
    "After the last switchback, the whole valley opened up beneath us.",
    "On the descent, all I could hear was the wind and the freewheel.",
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sheet", type=Path)
    parser.add_argument("voices", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as work:
        working = Path(work)
        speech = []
        for index, text in enumerate(SCRIPT):
            number = index + 1
            shot = DEMO / f"shot-{number}.jpg"
            ffmpeg(
                "-i",
                str(args.sheet.resolve()),
                "-vf",
                f"crop=iw/2:ih/2:(iw/2)*{index % 2}:(ih/2)*{index // 2},scale=960:540",
                "-frames:v",
                "1",
                "-q:v",
                "3",
                str(shot),
            )
            voice = args.voices.resolve() / f"{number}.wav"
            with wave.open(str(voice)) as wav:
                duration = wav.getnframes() / wav.getframerate()
            start = index * 7 + 0.65
            end = min((index + 1) * 7 - 0.1, start + duration)
            speech.append(
                {"id": f"T{number:03d}", "start": start, "end": round(end, 2), "text": text}
            )
            ffmpeg(
                "-i",
                str(shot),
                "-i",
                str(voice),
                "-vf",
                "scale=1920:1080,zoompan=z='1+on*0.00036':x='iw/2-iw/zoom/2':"
                "y='ih/2-ih/zoom/2':d=210:s=960x540:fps=30,format=yuv420p",
                "-af",
                "adelay=650:all=1,apad",
                "-t",
                "7",
                "-c:v",
                "libx264",
                "-preset",
                "fast",
                "-crf",
                "21",
                "-threads",
                "2",
                "-c:a",
                "aac",
                "-ar",
                "44100",
                "-ac",
                "1",
                f"shot-{number}.mp4",
                cwd=working,
            )
        (working / "shots.txt").write_text(
            "".join(f"file shot-{number}.mp4\n" for number in range(1, 5)),
            encoding="ascii",
        )
        ffmpeg(
            "-f",
            "concat",
            "-safe",
            "1",
            "-i",
            "shots.txt",
            "-c",
            "copy",
            "-movflags",
            "+faststart",
            str(DEMO / "alpine-descent.mp4"),
            cwd=working,
        )
        (DEMO / "transcript.json").write_text(json.dumps(speech, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
