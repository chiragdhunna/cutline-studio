from types import SimpleNamespace

from cutline.agent import AgenticOrchestrator, score_plan_quality
from cutline.config import Settings
from cutline.models import (
    Analysis,
    AudioEvidence,
    Caption,
    Clip,
    EditOptions,
    EditPlan,
    MediaInfo,
    Scene,
    Speech,
)


def _analysis():
    return Analysis(
        media=MediaInfo(duration=30, width=960, height=540, has_audio=True),
        scenes=[
            Scene(id="S001", start=0, end=10, change=0.4, motion=0.3),
            Scene(id="S002", start=10, end=20, change=0.5, motion=0.4),
            Scene(id="S003", start=20, end=30, change=0.5, motion=0.5),
        ],
        speech=[
            Speech(id="T001", start=1.0, end=3.0, text="First idea."),
            Speech(id="T002", start=11.0, end=13.0, text="Second idea."),
        ],
        audio=AudioEvidence(rms_dbfs=-18, tempo_bpm=118, energy_by_second=[0.35] * 30),
        transcription_source="whisper",
    )


def _plan(
    *,
    duration: float,
    scenes: list[str],
    speech_ids: list[list[str]],
    captions: int,
) -> EditPlan:
    clips = []
    cursor = 0.0
    for index, scene_id in enumerate(scenes, 1):
        next_cursor = cursor + duration / len(scenes)
        clips.append(
            Clip(
                candidate_id=f"C{index:03}",
                source_start=cursor,
                source_end=next_cursor,
                output_start=cursor,
                output_end=next_cursor,
                scene_id=scene_id,
                speech_ids=speech_ids[index - 1],
                reason="Evidence based selection.",
            )
        )
        cursor = next_cursor
    caption_rows = [
        Caption(start=i, end=i + 0.8, text=f"Caption {i}", speech_id="T001")
        for i in range(captions)
    ]
    return EditPlan(
        title="Test plan",
        clips=clips,
        captions=caption_rows,
        duration=duration,
        music_id="none",
        music_name="Original audio",
        music_reason="",
        planner="local",
        model=None,
        prompt_version="test",
    )


def test_score_plan_quality_balances_key_signals():
    analysis = _analysis()
    plan = _plan(duration=15, scenes=["S001", "S002"], speech_ids=[["T001"], ["T002"]], captions=2)

    quality = score_plan_quality(plan, analysis, requested_duration=15)

    assert 0.0 <= quality["overall"] <= 1.0
    assert quality["duration_fit"] == 1.0
    assert quality["speech_coverage"] == 1.0


def test_agentic_mvp_retries_and_selects_best_attempt(monkeypatch):
    settings = Settings(agentic_enabled=True, agentic_mode="mvp", agentic_max_iterations=3)
    orchestrator = AgenticOrchestrator(settings)
    analysis = _analysis()
    options = EditOptions(duration=15, tone="cinematic")
    calls = []

    low = _plan(duration=6, scenes=["S001"], speech_ids=[["T001"]], captions=0)
    high = _plan(
        duration=15,
        scenes=["S001", "S002", "S003"],
        speech_ids=[["T001"], ["T002"], []],
        captions=3,
    )

    def fake_plan_edit(*_args, **kwargs):
        calls.append(kwargs)
        return low if len(calls) == 1 else high

    monkeypatch.setattr("cutline.agent.plan_edit", fake_plan_edit)

    result = orchestrator.run(analysis, options, "job-123")

    assert result.report["mode"] == "mvp"
    assert len(result.report["attempts"]) == 2
    assert result.report["selected_iteration"] == 2
    assert result.report["final_passed"] is True
    assert result.plan.duration == 15


def test_agentic_v1_includes_retriever_context_and_roles(monkeypatch):
    settings = Settings(
        agentic_enabled=True,
        agentic_mode="v1",
        agentic_max_iterations=2,
        rag_enabled=True,
    )
    rag_store = SimpleNamespace(
        retrieve=lambda *_args, **_kwargs: [{"text": "Prefer complete spoken moments."}],
    )
    orchestrator = AgenticOrchestrator(settings, rag_store=rag_store)
    analysis = _analysis()
    options = EditOptions(duration=15, tone="cinematic")

    plan = _plan(duration=15, scenes=["S001", "S002"], speech_ids=[["T001"], ["T002"]], captions=2)

    monkeypatch.setattr("cutline.agent.plan_edit", lambda *_args, **_kwargs: plan)

    result = orchestrator.run(analysis, options, "job-456")

    assert result.report["mode"] == "v1"
    assert result.report["context_items"] == 1
    assert result.report["attempts"][0]["roles"][0] == "retriever-agent"
