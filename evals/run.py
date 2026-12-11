"""Evaluate the planner against small, hand-labeled source-evidence fixtures."""

import argparse
import json
from pathlib import Path

from cutline.config import Settings
from cutline.models import Analysis, EditOptions
from cutline.planner import build_candidates, plan_edit


def evaluate(case: dict, settings: Settings) -> dict:
    duration = len(case["scene_motion"]) * 5
    analysis = Analysis.model_validate(
        {
            "media": {"duration": duration, "width": 960, "height": 540, "has_audio": True},
            "scenes": [
                {
                    "id": f"S{index + 1:03}",
                    "start": index * 5,
                    "end": (index + 1) * 5,
                    "motion": motion,
                    "change": 0.55,
                }
                for index, motion in enumerate(case["scene_motion"])
            ],
            "speech": [
                {"id": f"T{index + 1:03}", "start": start, "end": end, "text": text}
                for index, (start, end, text) in enumerate(case["speech"])
            ],
            "audio": {"tempo_bpm": 118 if case["tone"] == "energetic" else 84, "rms_dbfs": -23},
            "transcription_source": "whisper" if case["speech"] else "silent",
        }
    )
    options = EditOptions(tone=case["tone"])
    plan = plan_edit(analysis, options, settings)
    known = {candidate.id: candidate for candidate in build_candidates(analysis, options.duration)}
    preferred = set(case["preferred_scenes"])
    recall = len({clip.scene_id for clip in plan.clips} & preferred) / len(preferred)
    source_texts = {speech.id: speech.text for speech in analysis.speech}
    valid_cuts = all(
        clip.candidate_id in known
        and known[clip.candidate_id].start == clip.source_start
        and known[clip.candidate_id].end == clip.source_end
        for clip in plan.clips
    ) and all(
        a.source_end <= b.source_start for a, b in zip(plan.clips, plan.clips[1:], strict=False)
    )
    captions_grounded = all(
        cue.text == source_texts.get(cue.speech_id) and 0 <= cue.start < cue.end <= plan.duration
        for cue in plan.captions
    )
    gate = (
        valid_cuts
        and captions_grounded
        and recall >= case["required_recall"]
        and 0.65 <= plan.duration / options.duration <= 1.0
        and len(plan.captions) >= case["required_captions"]
    )
    return {
        "case": case["id"],
        "planner": plan.planner,
        "fallback": plan.fallback_reason,
        "valid_cuts": valid_cuts,
        "captions_grounded": captions_grounded,
        "preferred_scene_recall": round(recall, 3),
        "captions": len(plan.captions),
        "duration_ratio": round(plan.duration / options.duration, 3),
        "passed": gate,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--llm", action="store_true", help="Require the configured LLM path to pass."
    )
    args = parser.parse_args()
    settings = Settings.from_env() if args.llm else Settings()
    cases = json.loads(Path(__file__).with_name("cases.json").read_text(encoding="utf-8"))
    results = [evaluate(case, settings) for case in cases]
    print(json.dumps(results, indent=2))
    return (
        0
        if all(row["passed"] and (not args.llm or row["planner"] == "llm") for row in results)
        else 1
    )


if __name__ == "__main__":
    raise SystemExit(main())
