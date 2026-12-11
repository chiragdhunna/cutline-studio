from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from cutline.config import Settings
from cutline.models import Analysis, EditOptions, EditPlan
from cutline.planner import plan_edit, request_decision

Tone = str


@dataclass(frozen=True)
class AgentResult:
    plan: EditPlan
    report: dict[str, Any]


def _clip_01(value: float) -> float:
    return max(0.0, min(1.0, value))


def score_plan_quality(
    plan: EditPlan,
    analysis: Analysis,
    requested_duration: float,
) -> dict[str, float]:
    speech_ids = {speech_id for clip in plan.clips for speech_id in clip.speech_ids}
    speech_total = len(analysis.speech)
    speech_coverage = len(speech_ids) / speech_total if speech_total else 1.0
    unique_scenes = len({clip.scene_id for clip in plan.clips})
    expected_scenes = max(1, min(len(plan.clips), len(analysis.scenes)))
    scene_diversity = unique_scenes / expected_scenes
    duration_ratio = _clip_01(plan.duration / max(0.001, requested_duration))
    duration_fit = 1 - abs(1 - duration_ratio)
    caption_ratio = (
        _clip_01(len(plan.captions) / max(1, len(plan.clips))) if analysis.speech else 1.0
    )
    planner_bonus = 0.02 if plan.planner == "llm" else 0.0
    score = (
        duration_fit * 0.38
        + _clip_01(speech_coverage) * 0.25
        + _clip_01(scene_diversity) * 0.2
        + _clip_01(caption_ratio) * 0.17
        + planner_bonus
    )
    return {
        "overall": round(_clip_01(score), 4),
        "duration_fit": round(_clip_01(duration_fit), 4),
        "speech_coverage": round(_clip_01(speech_coverage), 4),
        "scene_diversity": round(_clip_01(scene_diversity), 4),
        "caption_ratio": round(_clip_01(caption_ratio), 4),
    }


def _target_threshold(mode: str) -> float:
    return 0.66 if mode == "mvp" else 0.74


def _tone_schedule(base_tone: Tone, mode: str) -> list[Tone]:
    pool = [base_tone, "energetic", "cinematic", "minimal"]
    unique = []
    for tone in pool:
        if tone not in unique:
            unique.append(tone)
    return unique[:2] if mode == "mvp" else unique


def _variant_options(base: EditOptions, *, tone: Tone) -> EditOptions:
    return base.model_copy(update={"tone": tone})


class AgenticOrchestrator:
    def __init__(self, settings: Settings, rag_store=None):
        self.settings = settings
        self.rag_store = rag_store

    def _retriever_context(
        self,
        analysis: Analysis,
        options: EditOptions,
        job_id: str,
    ) -> list[dict[str, Any]]:
        if not self.rag_store or not self.settings.rag_enabled:
            return []
        query = (
            f"agentic planning brief: {options.tone} tone, {options.duration}s target, "
            f"{options.aspect} aspect, captions {'on' if options.captions else 'off'}, "
            f"music {'on' if options.music else 'off'}. "
            + " ".join(row.text[:240] for row in analysis.speech[:8])
        )
        return self.rag_store.retrieve(query, tone=options.tone, source_id=job_id, limit=8)

    @staticmethod
    def _critic_feedback(metrics: dict[str, float], threshold: float) -> list[str]:
        notes = []
        if metrics["duration_fit"] < 0.9:
            notes.append("Improve duration fit to the requested target.")
        if metrics["speech_coverage"] < 0.55:
            notes.append("Increase coverage of complete spoken moments.")
        if metrics["scene_diversity"] < 0.5:
            notes.append("Increase diversity of selected scenes.")
        if metrics["overall"] < threshold and not notes:
            notes.append("Improve overall cohesion and evidence grounding.")
        return notes

    def _guided_decider(
        self,
        context_rows: list[dict[str, Any]],
        critic_notes: list[str],
    ) -> Callable:
        context = [row["text"] for row in context_rows[:3]]

        def decide(evidence: dict, settings: Settings):
            if context:
                evidence = {**evidence, "agent_retriever_guidance": context}
            if critic_notes:
                evidence = {**evidence, "agent_critic_guidance": critic_notes}
            return request_decision(evidence, settings)

        return decide

    def run(self, analysis: Analysis, options: EditOptions, job_id: str) -> AgentResult:
        mode = self.settings.agentic_mode
        max_iterations = max(1, self.settings.agentic_max_iterations)
        threshold = _target_threshold(mode)
        tones = _tone_schedule(options.tone, mode)
        context_rows = self._retriever_context(analysis, options, job_id) if mode == "v1" else []

        attempts: list[dict[str, Any]] = []
        best_plan = None
        best_metrics = None
        critic_notes: list[str] = []

        for index in range(max_iterations):
            tone = tones[index % len(tones)]
            variant_options = _variant_options(options, tone=tone)
            planner_role = "planner-agent"
            if mode == "v1":
                decision_fn = self._guided_decider(context_rows, critic_notes)
                plan = plan_edit(
                    analysis,
                    variant_options,
                    self.settings,
                    decide=decision_fn,
                    rag_store=self.rag_store,
                    job_id=job_id,
                )
            else:
                plan = plan_edit(
                    analysis,
                    variant_options,
                    self.settings,
                    rag_store=self.rag_store,
                    job_id=job_id,
                )

            metrics = score_plan_quality(plan, analysis, float(options.duration))
            critic_notes = self._critic_feedback(metrics, threshold)
            passed = metrics["overall"] >= threshold
            attempt = {
                "iteration": index + 1,
                "mode": mode,
                "roles": [
                    "retriever-agent" if mode == "v1" else "context-agent",
                    planner_role,
                    "critic-agent",
                ],
                "tone_variant": tone,
                "planner": plan.planner,
                "model": plan.model,
                "fallback_reason": plan.fallback_reason,
                "quality": metrics,
                "passed": passed,
                "critic_feedback": critic_notes,
            }
            attempts.append(attempt)

            if best_metrics is None or metrics["overall"] > best_metrics["overall"]:
                best_plan = plan
                best_metrics = metrics

            if passed:
                best_plan = plan
                best_metrics = metrics
                break

        assert best_plan is not None
        assert best_metrics is not None
        report = {
            "enabled": True,
            "mode": mode,
            "max_iterations": max_iterations,
            "threshold": threshold,
            "context_items": len(context_rows),
            "attempts": attempts,
            "selected_iteration": next(
                (row["iteration"] for row in attempts if row["quality"] == best_metrics),
                attempts[-1]["iteration"],
            ),
            "final_quality": best_metrics,
            "final_passed": best_metrics["overall"] >= threshold,
        }
        return AgentResult(plan=best_plan, report=report)
