import wave

from cutline.models import AudioEvidence
from cutline.music import TRACKS, rank_tracks, synthesize


def test_rank_tracks_prefers_energetic_high_tempo_audio():
    audio = AudioEvidence(rms_dbfs=-18, tempo_bpm=122)

    ranked = rank_tracks("energetic", audio)

    assert ranked[0].id == "switchback"
    assert {track.id for track in ranked} == {track.id for track in TRACKS}


def test_rank_tracks_handles_missing_audio_metrics():
    ranked = rank_tracks("minimal", AudioEvidence())
    assert len(ranked) == len(TRACKS)
    assert ranked[0].tone == "minimal"


def test_synthesize_creates_pcm_wav_with_expected_duration(tmp_path):
    destination = tmp_path / "music.wav"

    synthesize("switchback", 1.5, destination)

    assert destination.exists()
    with wave.open(str(destination), "rb") as stream:
        assert stream.getnchannels() == 1
        assert stream.getsampwidth() == 2
        assert stream.getframerate() == 32000
        frames = stream.getnframes()
        assert abs(frames / 32000 - 1.5) < 0.02
        assert stream.readframes(256)
