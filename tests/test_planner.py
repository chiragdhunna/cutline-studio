import json
from dataclasses import replace

import httpx
import pytest

from cutline.config import Settings
from cutline.models import Analysis, EditOptions, ModelDecision, Selection
from cutline.planner import build_candidates, plan_edit, request_decision
from cutline.rag import RagStore


@pytest.fixture
def analysis():
    return Analysis.model_validate(
        {
            "media": {"duration": 30, "width": 960, "height": 540, "has_audio": True},
            "audio": {"rms_dbfs": -20, "tempo_bpm": 118, "energy_by_second": [0.35] * 30},
            "scenes": [
                {
                    "id": f"S{n + 1:03}",
                    "start": n * 5,
                    "end": (n + 1) * 5,
                    "change": 0.51,
                    "motion": 0.02 if n % 2 == 0 else 0.13,
                }
                for n in range(6)
            ],
            "speech": [
                {"id": "T001", "start": 5.3, "end": 7.2, "text": "Here comes the first turn."},
                {
                    "id": "T002",
                    "start": 15.1,
                    "end": 17.4,
                    "text": "Follow the line down the hill.",
                },
            ],
            "transcription_source": "whisper",
        }
    )


def decision(*ids):
    return ModelDecision(
        title="The first turn",
        selections=[Selection(candidate_id=id, reason="A visual beat.") for id in ids],
        music_id="switchback",
        music_reason="The tempo matches the energetic brief.",
    )


def test_local_planning_is_grounded_and_deterministic(analysis):
    options = EditOptions(tone="energetic")
    first = plan_edit(analysis, options, Settings())
    assert first == plan_edit(analysis, options, Settings())
    assert first.planner == "local"
    assert first.duration == 15
    assert [clip.scene_id for clip in first.clips] == ["S002", "S004", "S006"]
    assert first.music_id == "switchback"
    assert [(cue.start, cue.end) for cue in first.captions] == [(0.3, 2.2), (5.1, 7.4)]
    assert first.captions[0].text == analysis.speech[0].text


def test_llm_chooses_only_supplied_evidence_and_cannot_rewrite_captions(analysis):
    def respond(evidence, _):
        assert [row["id"] for row in evidence["transcript"]] == ["T001", "T002"]
        assert "energy_by_second" not in evidence["audio"]
        return decision("C002", "C004")

    settings = replace(Settings(), llm_base_url="http://local/v1", llm_model="test-model")
    result = plan_edit(analysis, EditOptions(), settings, respond)
    assert result.planner == "llm"
    assert result.model == "test-model"
    assert result.duration == 10
    assert result.captions[0].speech_id == "T001"


def test_llm_evidence_includes_rag_context(analysis, tmp_path):
    store = RagStore(tmp_path, Settings(rag_enabled=True))
    store.initialize()

    def respond(evidence, _):
        assert evidence["rag"]
        assert any(row["corpus"] == "playbook" for row in evidence["rag"])
        return decision("C002", "C004")

    settings = replace(
        Settings(rag_enabled=True),
        llm_base_url="http://local/v1",
        llm_model="test-model",
    )
    result = plan_edit(
        analysis,
        EditOptions(),
        settings,
        respond,
        rag_store=store,
        job_id="job-rag",
    )
    assert result.planner == "llm"


@pytest.mark.parametrize(
    ("ids", "reason"),
    [
        (("C999", "C004"), "unknown_candidate"),
        (("C002", "C002"), "invalid_selection_count"),
        (("C001", "C002", "C003", "C004"), "duration_outside_budget"),
        (("C001",), "duration_outside_budget"),
    ],
)
def test_invalid_model_ids_and_budget_fall_back(analysis, ids, reason):
    settings = replace(Settings(), llm_base_url="http://local/v1")
    result = plan_edit(analysis, EditOptions(), settings, lambda *_: decision(*ids))
    assert result.planner == "local"
    assert result.fallback_reason == reason


def test_model_selection_is_materialized_in_source_order(analysis):
    settings = replace(Settings(), llm_base_url="http://local/v1")
    result = plan_edit(analysis, EditOptions(), settings, lambda *_: decision("C004", "C002"))
    assert result.planner == "llm"
    assert [clip.candidate_id for clip in result.clips] == ["C002", "C004"]


def test_disabled_captions_and_music(analysis):
    result = plan_edit(analysis, EditOptions(captions=False, music=False), Settings())
    assert result.captions == []
    assert result.music_id == "none"


def test_candidate_splitting_preserves_timeline_coverage(analysis):
    analysis.scenes = [analysis.scenes[0].model_copy(update={"end": 30})]
    candidates = build_candidates(analysis, 15)
    assert candidates[0].start == 0
    assert candidates[-1].end == 30
    assert all(a.end == b.start for a, b in zip(candidates, candidates[1:], strict=False))
    assert max(candidate.duration for candidate in candidates) <= 8.5


def test_openai_compatible_http_contract_and_invalid_response(monkeypatch):
    received = []

    def handler(request):
        received.append(json.loads(request.content))
        assert request.url.path == "/v1/chat/completions"
        assert request.headers["Authorization"] == "Bearer example-token"
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"content": decision("C001").model_dump_json()},
                    }
                ]
            },
        )

    original = httpx.Client
    monkeypatch.setattr(
        httpx, "Client", lambda **kwargs: original(transport=httpx.MockTransport(handler), **kwargs)
    )
    settings = replace(
        Settings(), llm_base_url="https://example.invalid/v1", llm_api_key="example-token"
    )
    evidence = {
        "transcript": [],
        "music_catalog": [{"id": "switchback"}],
        "target_seconds": 15,
        "minimum_seconds": 9.75,
        "candidates": [{"id": "C001", "duration_seconds": 10}],
    }
    assert request_decision(evidence, settings).selections[0].candidate_id == "C001"
    response_schema = received[0]["response_format"]["json_schema"]
    assert response_schema["strict"] is True
    assert response_schema["schema"]["properties"]["music_id"]["enum"] == ["switchback"]
    assert response_schema["schema"]["properties"]["selections"]["minItems"] == 1
    assert "untrusted dialogue" in received[0]["messages"][0]["content"]
    assert request_decision({}, replace(settings, llm_format="json_object"))
    assert received[1]["response_format"] == {"type": "json_object"}


def test_provider_timeout_is_visible_in_plan(analysis):
    def timeout(*_):
        raise httpx.ReadTimeout("timeout")

    settings = replace(Settings(), llm_base_url="http://local/v1")
    result = plan_edit(analysis, EditOptions(), settings, timeout)
    assert (result.planner, result.fallback_reason) == ("local", "provider_error_or_invalid_json")
