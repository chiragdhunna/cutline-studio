import hashlib
import json
import logging
import math
import sqlite3
from contextlib import closing
from pathlib import Path

import httpx

from cutline.config import Settings

LOGGER = logging.getLogger(__name__)

PLAYBOOKS = [
    (
        "cinematic",
        "Cinematic edit playbook",
        "Prefer complete spoken moments and visually distinct scenes. Preserve source chronology. "
        "Choose longer clips for emotional context, avoid abrupt pauses, and use motion as a "
        "secondary signal. Keep at least one distinctive wide or establishing scene.",
    ),
    (
        "energetic",
        "Energetic edit playbook",
        "Favor high-motion and high-audio-energy scenes, but preserve complete spoken ideas. "
        "Use short source clips and scene changes near meaningful speech boundaries. Do not cut "
        "inside a word or overlap selected source ranges.",
    ),
    (
        "minimal",
        "Minimal edit playbook",
        "Favor calm, low-motion scenes and complete moments. Minimize scene switches. Preserve "
        "continuous meaning and omit repetitive or redundant footage.",
    ),
]


class RagStore:
    def __init__(self, root: Path, settings: Settings | None = None):
        self.root = root
        self.database = root / "rag.sqlite3"
        self.settings = settings or Settings()

    def connect(self):
        connection = sqlite3.connect(self.database, timeout=10)
        connection.row_factory = sqlite3.Row
        return closing(connection)

    def initialize(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        with self.connect() as connection, connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS rag_chunks (
                    id TEXT PRIMARY KEY,
                    corpus TEXT NOT NULL,
                    source_id TEXT NOT NULL,
                    text TEXT NOT NULL,
                    metadata TEXT NOT NULL,
                    embedding TEXT
                )
            """)
            try:
                connection.execute(
                    "CREATE VIRTUAL TABLE IF NOT EXISTS rag_fts "
                    "USING fts5(chunk_id UNINDEXED, corpus UNINDEXED, text)"
                )
            except sqlite3.Error:
                LOGGER.warning(
                    "SQLite FTS5 is unavailable; RAG retrieval will use lexical fallback"
                )
            for tone, title, text in PLAYBOOKS:
                self.index_document(
                    connection,
                    corpus="playbook",
                    source_id=f"playbook-{tone}",
                    text=f"{title}\n{text}",
                    metadata={"tone": tone, "title": title},
                )

    def index_document(
        self,
        connection,
        *,
        corpus: str,
        source_id: str,
        text: str,
        metadata: dict,
    ) -> bool:
        clean = " ".join(text.split())
        if not clean:
            return False
        identifier = hashlib.sha256(f"{corpus}:{source_id}:{clean}".encode()).hexdigest()
        embedding = self._embed([clean])[0] if self.settings.rag_embeddings else None
        existing = connection.execute(
            "SELECT id FROM rag_chunks WHERE id=?", (identifier,)
        ).fetchone()
        if existing:
            return False
        connection.execute(
            "INSERT INTO rag_chunks(id, corpus, source_id, text, metadata, embedding) "
            "VALUES(?,?,?,?,?,?)",
            (
                identifier,
                corpus,
                source_id,
                clean,
                json.dumps(metadata, ensure_ascii=False),
                json.dumps(embedding) if embedding is not None else None,
            ),
        )
        try:
            connection.execute(
                "INSERT INTO rag_fts(chunk_id, corpus, text) VALUES(?,?,?)",
                (identifier, corpus, clean),
            )
        except sqlite3.Error:
            pass
        connection.commit()
        return True

    def index_transcript(self, source_id: str, speech: list) -> int:
        if not speech:
            return 0
        chunks = []
        current = []
        start = speech[0].start
        for row in speech:
            if current and row.end - start > 45:
                chunks.append((start, current[-1].end, current))
                current = []
                start = row.start
            current.append(row)
        if current:
            chunks.append((start, current[-1].end, current))

        added = 0
        with self.connect() as connection:
            for chunk_start, chunk_end, rows in chunks:
                text = " ".join(row.text for row in rows)
                added += self.index_document(
                    connection,
                    corpus="transcript",
                    source_id=source_id,
                    text=text,
                    metadata={
                        "start": round(chunk_start, 3),
                        "end": round(chunk_end, 3),
                        "speech_ids": [row.id for row in rows],
                    },
                )
        return added

    def index_memory(self, source_id: str, options, plan) -> bool:
        selected = [
            {
                "candidate_id": clip.candidate_id,
                "source_start": clip.source_start,
                "source_end": clip.source_end,
                "reason": clip.reason,
            }
            for clip in plan.clips
        ]
        text = (
            f"{options.tone} edit titled {plan.title}. "
            f"Duration {plan.duration:.1f} seconds. "
            f"Music {plan.music_name}. "
            + " ".join(f"{clip.candidate_id}: {clip.reason}" for clip in plan.clips)
        )
        with self.connect() as connection:
            return self.index_document(
                connection,
                corpus="memory",
                source_id=source_id,
                text=text,
                metadata={
                    "tone": options.tone,
                    "aspect": options.aspect,
                    "title": plan.title,
                    "duration": plan.duration,
                    "music_id": plan.music_id,
                    "selections": selected,
                },
            )

    def _embed(self, texts: list[str]) -> list[list[float] | None]:
        if not self.settings.llm_base_url or not self.settings.rag_embeddings:
            return [None] * len(texts)
        model = self.settings.rag_embedding_model or self.settings.llm_model
        try:
            headers = (
                {"Authorization": f"Bearer {self.settings.llm_api_key}"}
                if self.settings.llm_api_key
                else {}
            )
            with httpx.Client(timeout=httpx.Timeout(20, connect=5)) as client:
                response = client.post(
                    f"{self.settings.llm_base_url.rstrip('/')}/embeddings",
                    headers=headers,
                    json={"model": model, "input": texts},
                )
                response.raise_for_status()
                rows = response.json()["data"]
                return [rows[index]["embedding"] for index in range(len(texts))]
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as exc:
            LOGGER.warning("RAG embedding failed (%s); using lexical retrieval", type(exc).__name__)
            return [None] * len(texts)

    def retrieve(
        self,
        query: str,
        *,
        tone: str,
        source_id: str,
        limit: int = 8,
    ) -> list[dict]:
        with self.connect() as connection:
            rows = connection.execute(
                "SELECT id, corpus, source_id, text, metadata, embedding "
                "FROM rag_chunks "
                "WHERE NOT (corpus='transcript' AND source_id=?)",
                (source_id,),
            ).fetchall()
            # Include current-job transcript chunks, which are especially useful for retrieval.
            rows.extend(
                connection.execute(
                    "SELECT id, corpus, source_id, text, metadata, embedding "
                    "FROM rag_chunks WHERE corpus='transcript' AND source_id=?",
                    (source_id,),
                ).fetchall()
            )

            query_embedding = self._embed([query])[0]
            scored = []
            for row in rows:
                metadata = json.loads(row["metadata"])
                lexical = self._lexical_score(query, row["text"])
                if row["corpus"] == "playbook" and metadata.get("tone") == tone:
                    lexical += 0.6
                if row["corpus"] == "memory" and metadata.get("tone") == tone:
                    lexical += 0.25
                semantic = 0.0
                if query_embedding is not None and row["embedding"]:
                    try:
                        semantic = self._cosine(
                            query_embedding,
                            json.loads(row["embedding"]),
                        )
                    except (TypeError, ValueError):
                        semantic = 0.0
                score = lexical + (0.7 * semantic if semantic > 0 else 0)
                if score > 0:
                    scored.append(
                        {
                            "corpus": row["corpus"],
                            "source_id": row["source_id"],
                            "text": row["text"][:1000],
                            "metadata": metadata,
                            "score": round(score, 4),
                        }
                    )
        scored.sort(key=lambda item: (-item["score"], item["corpus"], item["source_id"]))
        return scored[:limit]

    @staticmethod
    def _lexical_score(query: str, text: str) -> float:
        query_terms = {
            term.strip(".,!?;:\"'()[]{}").lower()
            for term in query.split()
            if len(term.strip(".,!?;:\"'()[]{}")) > 2
        }
        text_terms = {
            term.strip(".,!?;:\"'()[]{}").lower()
            for term in text.split()
            if len(term.strip(".,!?;:\"'()[]{}")) > 2
        }
        if not query_terms or not text_terms:
            return 0.0
        intersection = len(query_terms & text_terms)
        return intersection / math.sqrt(len(query_terms) * len(text_terms))

    @staticmethod
    def _cosine(left: list[float], right: list[float]) -> float:
        if not left or not right or len(left) != len(right):
            return 0.0
        dot = sum(a * b for a, b in zip(left, right, strict=True))
        norm_left = math.sqrt(sum(a * a for a in left))
        norm_right = math.sqrt(sum(b * b for b in right))
        if norm_left == 0 or norm_right == 0:
            return 0.0
        return dot / (norm_left * norm_right)
