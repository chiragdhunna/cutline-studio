from cutline.config import Settings
from cutline.models import Clip, EditOptions, EditPlan, Speech
from cutline.rag import RagStore


def test_rag_retrieves_playbook_and_transcript(tmp_path):
    store = RagStore(tmp_path, Settings(rag_enabled=True))
    store.initialize()
    store.index_transcript(
        "job-001",
        [
            Speech(
                id="T001",
                start=5.0,
                end=8.0,
                text="Follow the line down the steep hill.",
            )
        ],
    )

    results = store.retrieve(
        "energetic downhill hill",
        tone="energetic",
        source_id="job-001",
        limit=6,
    )

    assert results
    assert any(row["corpus"] == "transcript" for row in results)
    assert any(
        row["corpus"] == "playbook" and row["metadata"]["tone"] == "energetic" for row in results
    )


def test_rag_indexes_completed_edit_memory(tmp_path):
    store = RagStore(tmp_path, Settings(rag_enabled=True))
    store.initialize()
    options = EditOptions(tone="cinematic", duration=15)
    plan = EditPlan(
        title="Alpine descent",
        clips=[
            Clip(
                candidate_id="C002",
                source_start=5,
                source_end=10,
                output_start=0,
                output_end=5,
                scene_id="S002",
                speech_ids=["T001"],
                reason="A complete spoken turn.",
            )
        ],
        captions=[],
        duration=5,
        music_id="none",
        music_name="Original audio",
        music_reason="",
        planner="local",
        model=None,
        prompt_version="test",
    )

    assert store.index_memory("job-002", options, plan)
    results = store.retrieve(
        "cinematic complete spoken turn",
        tone="cinematic",
        source_id="job-new",
        limit=8,
    )
    assert any(row["corpus"] == "memory" and row["source_id"] == "job-002" for row in results)
