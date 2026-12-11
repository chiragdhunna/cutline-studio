import logging
import math
import wave
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from cutline.config import DEMO, Settings
from cutline.media import MediaError, extract_audio, probe
from cutline.models import Analysis, AudioEvidence, MediaInfo, Scene, Speech, Word

LOGGER = logging.getLogger(__name__)
SAMPLE_RATE = 4


def _frame_features(frame: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    small = cv2.resize(frame, (144, 81), interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    histogram = cv2.calcHist([hsv], [0, 1], None, [18, 8], [0, 180, 0, 256])
    cv2.normalize(histogram, histogram, norm_type=cv2.NORM_L1)
    return cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), histogram


def detect_scenes(source: Path, duration: float, directory: Path) -> list[Scene]:
    capture = cv2.VideoCapture(str(source), cv2.CAP_FFMPEG)
    if not capture.isOpened():
        raise MediaError(
            "OpenCV could not decode the video track. Try converting the source to MP4."
        )
    fps = capture.get(cv2.CAP_PROP_FPS)
    fps = fps if math.isfinite(fps) and fps > 0 else 24
    interval = max(1, round(fps / SAMPLE_RATE))
    scenes: list[Scene] = []
    start, cut_score, index = 0.0, 0.0, 0
    motions: list[float] = []
    previous = None
    thumbnail = None

    def close_scene(end: float) -> None:
        number = len(scenes) + 1
        name = f"scene-{number:03d}.jpg"
        saved = thumbnail is not None and cv2.imwrite(str(directory / name), thumbnail)
        scenes.append(
            Scene(
                id=f"S{number:03d}",
                start=round(start, 3),
                end=round(end, 3),
                change=round(cut_score, 3),
                motion=round(float(np.mean(motions)) if motions else 0, 3),
                thumbnail=name if saved else None,
            )
        )

    try:
        while index / fps < duration and capture.grab():
            position = index
            index += 1
            if position % interval:
                continue
            ok, frame = capture.retrieve()
            if not ok:
                continue
            stamp = capture.get(cv2.CAP_PROP_POS_MSEC) / 1000
            if stamp <= 0 or stamp >= duration:
                stamp = position / fps
            features = _frame_features(frame)
            if previous is None:
                thumbnail = cv2.resize(frame, (320, 180), interpolation=cv2.INTER_AREA)
            else:
                motion = float(np.mean(cv2.absdiff(previous[0], features[0])) / 255)
                distance = cv2.compareHist(previous[1], features[1], cv2.HISTCMP_BHATTACHARYYA)
                score = 0.55 * distance + 0.45 * min(1, motion * 3)
                if score >= 0.31 and stamp - start >= 0.85 and duration - stamp >= 0.5:
                    close_scene(stamp)
                    start, cut_score, motions = stamp, score, []
                    thumbnail = cv2.resize(frame, (320, 180), interpolation=cv2.INTER_AREA)
                else:
                    motions.append(motion)
            previous = features
    finally:
        capture.release()
    if previous is None:
        raise MediaError("No readable frames were found in the video.")
    close_scene(duration)
    return scenes


def read_pcm(wav: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(wav), "rb") as stream:
        if stream.getnchannels() != 1 or stream.getsampwidth() != 2:
            raise MediaError("Audio analysis requires mono 16-bit PCM.")
        samples = np.frombuffer(stream.readframes(stream.getnframes()), dtype="<i2")
        return samples.astype(np.float32) / 32768, stream.getframerate()


def analyze_audio(wav: Path) -> AudioEvidence:
    import librosa

    samples, sample_rate = read_pcm(wav)
    if not samples.size:
        return AudioEvidence()
    rms = float(np.sqrt(np.mean(samples**2)))
    energies = [
        float(np.sqrt(np.mean(samples[start : start + sample_rate] ** 2)))
        for start in range(0, samples.size, sample_rate)
    ]
    peaks = np.array([max(np.abs(part), default=0) for part in np.array_split(samples, 96)])
    max_peak = float(peaks.max())
    waveform = np.round(peaks / max(max_peak, 0.001), 3).tolist()
    if rms < 0.002 or samples.size < 3 * sample_rate:
        return AudioEvidence(
            rms_dbfs=round(20 * math.log10(max(rms, 0.00005)), 1),
            waveform=waveform,
            energy_by_second=[round(energy, 4) for energy in energies],
        )
    excerpt = samples[: 120 * sample_rate]
    onset = librosa.onset.onset_strength(y=excerpt, sr=sample_rate)
    tempo, beats = librosa.beat.beat_track(onset_envelope=onset, sr=sample_rate, trim=True)
    bpm = float(np.asarray(tempo).reshape(-1)[0])
    return AudioEvidence(
        rms_dbfs=round(20 * math.log10(rms), 1),
        tempo_bpm=round(bpm, 1) if len(beats) >= 4 and math.isfinite(bpm) and bpm > 0 else None,
        waveform=waveform,
        energy_by_second=[round(energy, 4) for energy in energies],
    )


@lru_cache(maxsize=2)
def _whisper_model(name: str, device: str, compute_type: str):
    from faster_whisper import WhisperModel

    return WhisperModel(name, device=device, compute_type=compute_type, cpu_threads=4)


def transcribe(wav: Path, media: MediaInfo, settings: Settings) -> list[Speech]:
    model = _whisper_model(
        settings.whisper_model,
        settings.whisper_device,
        settings.whisper_compute_type,
    )
    samples, sample_rate = read_pcm(wav)
    if sample_rate != 16000:
        raise MediaError("Whisper requires 16 kHz source audio.")
    segments, _ = model.transcribe(
        samples,
        word_timestamps=True,
        vad_filter=True,
        beam_size=3,
        condition_on_previous_text=False,
    )
    speech = []
    for segment in segments:
        start = max(0, round(segment.start, 3))
        end = min(media.duration, round(segment.end, 3))
        if start >= end or not segment.text.strip():
            continue
        words = [
            Word(start=max(start, item.start), end=min(end, item.end), text=item.word.strip())
            for item in segment.words or []
            if item.word.strip() and max(start, item.start) < min(end, item.end)
        ]
        speech.append(
            Speech(
                id=f"T{len(speech) + 1:03d}",
                start=start,
                end=end,
                text=segment.text.strip(),
                words=words,
            )
        )
    return speech


def analyze(source: Path, directory: Path, settings: Settings, *, sample: bool, progress):
    media = probe(source, limit=settings.max_video_seconds)
    progress("scenes", 19)
    scenes = detect_scenes(source, media.duration, directory)
    audio, speech, warnings = AudioEvidence(), [], []
    provenance = "silent"
    if media.has_audio:
        wav = directory / "audio.wav"
        try:
            progress("audio", 38)
            extract_audio(source, wav, media.duration)
            audio = analyze_audio(wav)
            progress("speech", 55)
            if sample:
                speech = [Speech.model_validate(row) for row in _demo_speech()]
                provenance = "demo-reference"
            elif audio.rms_dbfs is not None and audio.rms_dbfs > -54:
                try:
                    speech = transcribe(wav, media, settings)
                    provenance = "whisper"
                except Exception as exc:
                    LOGGER.warning("Speech model unavailable (%s)", type(exc).__name__)
                    provenance = "unavailable"
                    warnings.append("Whisper is unavailable. Speech captions were skipped.")
        finally:
            wav.unlink(missing_ok=True)
    return Analysis(
        media=media,
        scenes=scenes,
        speech=speech,
        audio=audio,
        transcription_source=provenance,
        warnings=warnings,
    )


def _demo_speech() -> list[dict]:
    import json

    return json.loads((DEMO / "transcript.json").read_text(encoding="utf-8"))
