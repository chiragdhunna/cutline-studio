# Cutline Studio

Cutline Studio is an evidence-grounded AI video editing workspace that turns raw footage into captioned highlight reels with verifiable planning artifacts.

![Cutline Studio showing the sample preview, source timeline and edit settings](docs/studio.png)

The repository includes:
- A browser workspace for uploads, review, and artifact download
- A FastAPI backend with SQLite-backed job orchestration
- Multimodal analysis (visual cuts, audio dynamics, speech)
- Deterministic + LLM planning modes
- Optional local RAG retrieval
- Agentic orchestration with two practical scopes: MVP and v1

## Core Capabilities

1. Multimodal evidence pipeline
- OpenCV scene boundaries and motion estimates
- Librosa tempo and waveform/energy analysis
- Whisper-based speech + word timestamps (optional extra)

2. Controlled planning
- Local deterministic planner by default
- LLM planning through OpenAI-compatible chat completions
- Strict output validation (IDs, duration budget, overlap checks)

3. Agentic AI orchestration (new)
- MVP scope: planner + critic retry loop
- v1 scope: retriever + planner + critic loop with guidance feedback
- Attempt tracing with quality metrics and selected iteration
- Downloadable agent report artifact: agentic-report.json

4. RAG and memory
- Playbook corpus, transcript chunks, and completed edit memory
- Lexical retrieval by default
- Optional semantic reranking with /embeddings

## Quick Start

Install uv and FFmpeg/FFprobe, then run:

```sh
uv sync --frozen --python 3.12 --extra whisper
uv run --frozen --extra whisper uvicorn cutline.api:app --host 127.0.0.1 --port 8765
```

Open http://127.0.0.1:8765.

Use the sample workflow first, then upload your own MP4, MOV, M4V, WebM, MKV, or AVI.

## Configuration

See [.env.example](.env.example) for all settings.

### LLM planning

```dotenv
# OPENAI_API_KEY=
# CUTLINE_LLM_API_KEY=
# CUTLINE_LLM_MODEL=gpt-4o-mini
# CUTLINE_LLM_BASE_URL=https://api.openai.com/v1
# CUTLINE_LLM_FORMAT=json_schema
```

### RAG retrieval

```dotenv
CUTLINE_RAG_ENABLED=true
CUTLINE_RAG_EMBEDDINGS=false
# CUTLINE_RAG_EMBEDDING_MODEL=text-embedding-model
```

### Agentic AI scopes

```dotenv
CUTLINE_AGENTIC_ENABLED=false
CUTLINE_AGENTIC_MODE=mvp
CUTLINE_AGENTIC_MAX_ITERATIONS=2
```

Mode semantics:
- mvp: lower-cost retry loop with planner + critic
- v1: richer loop that adds retrieval guidance and critic feedback injection

Suggested defaults:
- mvp: 2 iterations
- v1: 4 iterations

## Agentic Workflow

```mermaid
flowchart LR
        Input[Upload or Sample] --> Analyze[Multimodal Analysis]
        Analyze --> Retriever[Retriever Agent v1]
        Analyze --> Planner[Planner Agent]
        Retriever --> Planner
        Planner --> Critic[Critic Agent]
        Critic -->|Pass| Render[FFmpeg Render]
        Critic -->|Retry| Planner
        Render --> Artifacts[edit.mp4 captions.srt plan.json analysis.json agentic-report.json]
```

Quality signals used by the critic:
- Duration fit to requested target
- Speech coverage over detected transcript units
- Scene diversity across selected clips
- Caption density when speech exists

The selected best attempt is persisted in the report trace.

## Architecture

```mermaid
flowchart LR
        UI[Browser Workspace] --> API[FastAPI API]
        API --> DB[(jobs.sqlite3)]
        DB --> Worker[Background Worker]
        Worker --> CV[OpenCV Scene Detection]
        Worker --> Audio[Librosa Audio Features]
        Worker --> ASR[Whisper Transcription]
        CV --> Evidence[Candidate Evidence]
        Audio --> Evidence
        ASR --> Evidence
        Evidence --> Plan[Local Planner or LLM Planner]
        Evidence --> Agent[Agentic Orchestrator]
        Agent --> Plan
        Plan --> Validate[Plan Validation]
        Validate --> Render[FFmpeg Render]
        Render --> Files[Artifacts + Metrics]
        Files --> UI
```

## API Highlights

- GET /api/status
    - ffmpeg availability
    - planner mode/model
    - agentic enabled/mode/max iterations
- POST /api/jobs
    - upload + options or sample mode
- GET /api/jobs/{id}
    - status, stage, error, metrics
- GET /api/jobs/{id}/files/{name}
    - edit.mp4
    - captions.srt
    - plan.json
    - analysis.json
    - agentic-report.json (when agentic mode runs)

## Repository Layout

- cutline/analysis.py: multimodal feature extraction
- cutline/planner.py: deterministic and LLM planning logic
- cutline/agent.py: agentic orchestrator (mvp + v1)
- cutline/rag.py: local retrieval and optional embeddings
- cutline/render.py: ffmpeg assembly and subtitle burn-in
- cutline/jobs.py: queue + worker lifecycle
- cutline/api.py: FastAPI endpoints
- tests/: unit, pipeline, browser, and orchestrator tests

## Verification

Run all baseline checks:

```sh
uv run --frozen ruff check .
uv run --frozen ruff format --check .
uv run --frozen pytest -q --cov=cutline --cov-report=term-missing --cov-fail-under=85
uv run --frozen python -m evals.run
```

Optional extended checks:

```sh
uv run --frozen playwright install chromium
uv run --frozen --extra whisper pytest -q -m 'browser or whisper'
uv run --frozen --extra whisper pytest -q -m llm
uv run --frozen python -m evals.run --llm
```

## CI and PR Gating

GitHub Actions runs lint, tests, coverage gate, and eval checks on pull requests.
Configure branch protection in GitHub and require the required-checks status to enforce merge only after passing CI.

## Container

```sh
docker build -t cutline-studio .
docker run --rm -p 127.0.0.1:8765:8000 -v cutline-data:/app/.cutline cutline-studio
```

## Notes

- Browser playback depends on local codec support.
- Whisper model download occurs on first transcription run.
- Semantic RAG needs an OpenAI-compatible embeddings endpoint.
- Agentic mode improves robustness but can increase latency and token cost.
