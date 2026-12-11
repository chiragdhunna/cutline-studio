from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Tone = Literal["cinematic", "energetic", "minimal"]


class EditOptions(BaseModel):
    duration: Literal[15, 30, 60] = 15
    aspect: Literal["landscape", "portrait", "square"] = "landscape"
    tone: Tone = "cinematic"
    captions: bool = True
    music: bool = True


class MediaInfo(BaseModel):
    duration: float
    width: int
    height: int
    has_audio: bool


class Scene(BaseModel):
    id: str
    start: float
    end: float
    change: float
    motion: float
    thumbnail: str | None = None


class Word(BaseModel):
    start: float
    end: float
    text: str


class Speech(BaseModel):
    id: str
    start: float
    end: float
    text: str
    words: list[Word] = Field(default_factory=list)


class AudioEvidence(BaseModel):
    rms_dbfs: float | None = None
    tempo_bpm: float | None = None
    waveform: list[float] = Field(default_factory=list)
    energy_by_second: list[float] = Field(default_factory=list)


class Analysis(BaseModel):
    media: MediaInfo
    scenes: list[Scene]
    speech: list[Speech]
    audio: AudioEvidence
    transcription_source: Literal["whisper", "demo-reference", "silent", "unavailable"]
    warnings: list[str] = Field(default_factory=list)


class Candidate(BaseModel):
    id: str
    start: float
    end: float
    scene_id: str
    speech_ids: list[str]
    motion: float
    energy: float

    @property
    def duration(self) -> float:
        return round(self.end - self.start, 3)


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    candidate_id: str
    reason: str


class ModelDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    title: str
    selections: list[Selection]
    music_id: str
    music_reason: str


class Caption(BaseModel):
    start: float
    end: float
    text: str
    speech_id: str


class Clip(BaseModel):
    candidate_id: str
    source_start: float
    source_end: float
    output_start: float
    output_end: float
    scene_id: str
    speech_ids: list[str]
    reason: str


class EditPlan(BaseModel):
    title: str
    clips: list[Clip]
    captions: list[Caption]
    duration: float
    music_id: str
    music_name: str
    music_reason: str
    planner: Literal["llm", "local"]
    model: str | None = None
    prompt_version: str
    fallback_reason: str | None = None
