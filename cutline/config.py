import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv

PACKAGE = Path(__file__).resolve().parent
STATIC = PACKAGE / "static"
DEMO = STATIC / "demo"


@dataclass(frozen=True)
class Settings:
    data_dir: Path = field(default_factory=lambda: Path(".cutline").resolve())
    max_upload_mb: int = 250
    max_video_seconds: int = 600
    whisper_model: str = "base"
    whisper_device: str = "cpu"
    whisper_compute_type: str = "int8"
    llm_model: str = "gpt-4o-mini"
    llm_base_url: str = ""
    llm_api_key: str = field(default="", repr=False)
    llm_format: str = "json_schema"
    rag_enabled: bool = True
    rag_embeddings: bool = False
    rag_embedding_model: str = ""
    agentic_enabled: bool = False
    agentic_mode: str = "mvp"
    agentic_max_iterations: int = 2

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv()
        base_url = os.getenv("CUTLINE_LLM_BASE_URL", "")
        key = os.getenv("CUTLINE_LLM_API_KEY", "")
        if not key and (not base_url or urlsplit(base_url).hostname == "api.openai.com"):
            key = os.getenv("OPENAI_API_KEY", "")
        return cls(
            data_dir=Path(os.getenv("CUTLINE_DATA_DIR", ".cutline")).expanduser().resolve(),
            max_upload_mb=int(os.getenv("CUTLINE_MAX_UPLOAD_MB", "250")),
            max_video_seconds=int(os.getenv("CUTLINE_MAX_VIDEO_SECONDS", "600")),
            whisper_model=os.getenv("CUTLINE_WHISPER_MODEL", "base"),
            whisper_device=os.getenv("CUTLINE_WHISPER_DEVICE", "cpu"),
            whisper_compute_type=os.getenv("CUTLINE_WHISPER_COMPUTE_TYPE", "int8"),
            llm_model=os.getenv("CUTLINE_LLM_MODEL", "gpt-4o-mini"),
            llm_base_url=base_url or ("https://api.openai.com/v1" if key else ""),
            llm_api_key=key,
            llm_format=os.getenv("CUTLINE_LLM_FORMAT", "json_schema"),
            rag_enabled=os.getenv("CUTLINE_RAG_ENABLED", "true").lower() in {"1", "true", "yes"},
            rag_embeddings=os.getenv("CUTLINE_RAG_EMBEDDINGS", "false").lower()
            in {"1", "true", "yes"},
            rag_embedding_model=os.getenv("CUTLINE_RAG_EMBEDDING_MODEL", ""),
            agentic_enabled=os.getenv("CUTLINE_AGENTIC_ENABLED", "false").lower()
            in {"1", "true", "yes"},
            agentic_mode=(
                "v1" if os.getenv("CUTLINE_AGENTIC_MODE", "mvp").strip().lower() == "v1" else "mvp"
            ),
            agentic_max_iterations=max(
                1,
                int(
                    os.getenv(
                        "CUTLINE_AGENTIC_MAX_ITERATIONS",
                        "4"
                        if os.getenv("CUTLINE_AGENTIC_MODE", "mvp").strip().lower() == "v1"
                        else "2",
                    )
                ),
            ),
        )
