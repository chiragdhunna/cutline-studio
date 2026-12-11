from pathlib import Path

from cutline.config import Settings


def _clear_env(monkeypatch):
    keys = [
        "CUTLINE_DATA_DIR",
        "CUTLINE_MAX_UPLOAD_MB",
        "CUTLINE_MAX_VIDEO_SECONDS",
        "CUTLINE_WHISPER_MODEL",
        "CUTLINE_WHISPER_DEVICE",
        "CUTLINE_WHISPER_COMPUTE_TYPE",
        "CUTLINE_LLM_MODEL",
        "CUTLINE_LLM_BASE_URL",
        "CUTLINE_LLM_API_KEY",
        "CUTLINE_LLM_FORMAT",
        "CUTLINE_RAG_ENABLED",
        "CUTLINE_RAG_EMBEDDINGS",
        "CUTLINE_RAG_EMBEDDING_MODEL",
        "CUTLINE_AGENTIC_ENABLED",
        "CUTLINE_AGENTIC_MODE",
        "CUTLINE_AGENTIC_MAX_ITERATIONS",
        "OPENAI_API_KEY",
    ]
    for key in keys:
        monkeypatch.delenv(key, raising=False)


def test_from_env_uses_defaults_when_variables_absent(monkeypatch):
    _clear_env(monkeypatch)

    settings = Settings.from_env()

    assert settings.max_upload_mb == 250
    assert settings.max_video_seconds == 600
    assert settings.whisper_model == "base"
    assert settings.llm_base_url == ""
    assert settings.llm_api_key == ""
    assert settings.rag_enabled is True
    assert settings.rag_embeddings is False
    assert settings.agentic_enabled is False
    assert settings.agentic_mode == "mvp"
    assert settings.agentic_max_iterations == 2


def test_from_env_uses_openai_key_when_base_url_is_not_set(monkeypatch):
    _clear_env(monkeypatch)
    monkeypatch.setenv("OPENAI_API_KEY", "from-openai")

    settings = Settings.from_env()

    assert settings.llm_api_key == "from-openai"
    assert settings.llm_base_url == "https://api.openai.com/v1"


def test_from_env_does_not_infer_openai_key_for_custom_provider(monkeypatch):
    _clear_env(monkeypatch)
    monkeypatch.setenv("OPENAI_API_KEY", "from-openai")
    monkeypatch.setenv("CUTLINE_LLM_BASE_URL", "http://localhost:18081/v1")

    settings = Settings.from_env()

    assert settings.llm_api_key == ""
    assert settings.llm_base_url == "http://localhost:18081/v1"


def test_from_env_parses_numeric_and_boolean_values(monkeypatch, tmp_path):
    _clear_env(monkeypatch)
    monkeypatch.setenv("CUTLINE_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("CUTLINE_MAX_UPLOAD_MB", "64")
    monkeypatch.setenv("CUTLINE_MAX_VIDEO_SECONDS", "120")
    monkeypatch.setenv("CUTLINE_RAG_ENABLED", "no")
    monkeypatch.setenv("CUTLINE_RAG_EMBEDDINGS", "1")
    monkeypatch.setenv("CUTLINE_AGENTIC_ENABLED", "yes")
    monkeypatch.setenv("CUTLINE_AGENTIC_MODE", "v1")
    monkeypatch.setenv("CUTLINE_AGENTIC_MAX_ITERATIONS", "5")

    settings = Settings.from_env()

    assert settings.data_dir == Path(tmp_path / "data").resolve()
    assert settings.max_upload_mb == 64
    assert settings.max_video_seconds == 120
    assert settings.rag_enabled is False
    assert settings.rag_embeddings is True
    assert settings.agentic_enabled is True
    assert settings.agentic_mode == "v1"
    assert settings.agentic_max_iterations == 5


def test_from_env_normalizes_agentic_mode_and_min_iterations(monkeypatch):
    _clear_env(monkeypatch)
    monkeypatch.setenv("CUTLINE_AGENTIC_ENABLED", "true")
    monkeypatch.setenv("CUTLINE_AGENTIC_MODE", "random")
    monkeypatch.setenv("CUTLINE_AGENTIC_MAX_ITERATIONS", "0")

    settings = Settings.from_env()

    assert settings.agentic_enabled is True
    assert settings.agentic_mode == "mvp"
    assert settings.agentic_max_iterations == 1
