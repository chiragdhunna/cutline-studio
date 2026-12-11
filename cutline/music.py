import wave
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from cutline.models import AudioEvidence, Tone


@dataclass(frozen=True)
class Track:
    id: str
    name: str
    tone: Tone
    bpm: int
    energy: float
    midi: tuple[int, ...]


TRACKS = (
    Track("ridge-light", "Ridge Light", "cinematic", 84, 0.36, (45, 53, 48, 55)),
    Track("switchback", "Switchback", "energetic", 120, 0.75, (45, 48, 43, 50)),
    Track("open-air", "Open Air", "minimal", 68, 0.19, (48, 55, 45, 53)),
)
TRACK_BY_ID = {track.id: track for track in TRACKS}


def rank_tracks(tone: Tone, audio: AudioEvidence) -> list[Track]:
    loudness = audio.rms_dbfs if audio.rms_dbfs is not None else -32
    energy = max(0, min(1, (loudness + 46) / 36))

    def distance(track: Track) -> float:
        bpm = audio.tempo_bpm
        rhythm = min(abs(track.bpm - bpm * factor) for factor in (0.5, 1, 2)) if bpm else 0
        return (0 if track.tone == tone else 0.55) + rhythm / 120 + abs(track.energy - energy) * 0.3

    return sorted(TRACKS, key=distance)


def synthesize(track_id: str, duration: float, destination: Path) -> None:
    """Create an original repeating arrangement with a fixed seed and a soft envelope."""
    track = TRACK_BY_ID[track_id]
    rate = 32000
    time = np.arange(int(rate * duration), dtype=np.float64) / rate
    beat = time * track.bpm / 60
    bar = np.floor(beat / 4).astype(int) % 4
    note = np.take(track.midi, bar)
    root = 440 * 2 ** ((note - 69) / 12)
    phase = beat % 4
    pad_envelope = np.clip(phase * 3, 0, 1) * np.clip((4 - phase) * 3, 0, 1)
    root_phase = 2 * np.pi * np.cumsum(root) / rate
    fifth_phase = root_phase * 2 ** (7 / 12)
    pad = (np.sin(root_phase) + 0.34 * np.sin(fifth_phase)) * pad_envelope * 0.08
    arpeggio = np.take([0, 7, 12, 7, 3, 7, 10, 7], np.floor(beat * 2).astype(int) % 8)
    melody = root * 2 ** ((arpeggio + 12) / 12)
    pluck_phase = beat * 2 % 1
    pluck_time = pluck_phase * 30 / track.bpm
    envelope = np.minimum(pluck_time * 120, 1) * np.exp(-pluck_time * 12)
    lead = (
        (np.sin(2 * np.pi * melody * pluck_time) + 0.22 * np.sin(4 * np.pi * melody * pluck_time))
        * envelope
        * 0.09
    )
    kick_time = (beat % 1) * 60 / track.bpm
    kick = np.sin(2 * np.pi * (45 * kick_time + 3 * (1 - np.exp(-26 * kick_time))))
    kick = kick * np.minimum(kick_time * 150, 1) * np.exp(-kick_time * 17) * track.energy * 0.12
    fade = np.minimum(np.clip(time / 0.25, 0, 1), np.clip((duration - time) / 0.45, 0, 1))
    combined = (pad + lead + kick) * fade
    with wave.open(str(destination), "wb") as output:
        output.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        output.writeframes(np.round(combined * 32767).astype("<i2").tobytes())
