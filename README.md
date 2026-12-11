<div align="center">

# Cutline Studio

### Turn raw footage into a story worth sharing.

An evidence-grounded AI video editing workspace that finds the moments, builds the cut, and shows you why each clip made it in.

[![CI](https://github.com/chiragdhunna/cutline-studio/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/chiragdhunna/cutline-studio/actions/workflows/ci.yml)
![Python 3.11–3.13](https://img.shields.io/badge/python-3.11--3.13-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/API-FastAPI-009688?logo=fastapi&logoColor=white)

<br />

[Get started](#-get-started) · [See the workflow](#-how-it-works) · [Configure AI](#-ai-planning-rag--agents) · [Run checks](#-development--checks)

</div>

<br />

<a href="docs/example-edit.mp4"><img src="docs/studio.png" alt="Cutline Studio editing workspace with video preview, source timeline, and edit controls" width="100%"></a>

<div align="center">

**A complete edit, with its evidence in view.**<br />
[Watch the sample export](docs/example-edit.mp4) · [Inspect the edit plan](docs/example-plan.json) · [View the workflow diagram](docs/input-workflow.svg)

</div>

---

## ✨ The short version

Cutline analyzes a video, proposes a short highlight edit, and renders a captioned MP4. Review the timeline, transcript, selected clips, and planning evidence in the browser before downloading the result.

<table>
<tr>
<td width="33%" valign="top">
<strong>🎞️ Find the moments</strong><br />
Scene changes, motion, audio energy, and timestamped speech become structured evidence.
</td>
<td width="33%" valign="top">
<strong>🧠 Plan with guardrails</strong><br />
A deterministic planner works out of the box; an optional LLM can refine its candidate-based edit.
</td>
<td width="33%" valign="top">
<strong>📦 Render and inspect</strong><br />
FFmpeg creates the video, while the plan and analysis artifacts keep decisions reviewable.
</td>
</tr>
</table>

| At a glance | |
|:--|:--|
| **Inputs** | MP4, MOV, M4V, WebM, MKV, AVI, or the included demo |
| **Edit options** | 15 / 30 / 60 seconds · 16:9 / 9:16 / 1:1 · cinematic / energetic / minimal |
| **Outputs** | MP4, SRT captions, edit plan JSON, analysis JSON, optional agent report |
| **Stack** | FastAPI · SQLite · OpenCV · Librosa · Whisper · FFmpeg |
| **AI extras** | OpenAI-compatible LLM planning · local RAG · optional agentic orchestration |

## 🚀 Get started

### Requirements

- Python **3.11–3.13**
- [uv](https://docs.astral.sh/uv/)
- [FFmpeg and FFprobe](https://ffmpeg.org/download.html) available on `PATH`
- An FFmpeg build with `libx264` and `libass` for H.264 export and burned-in captions

### Install and launch

```sh
git clone https://github.com/chiragdhunna/cutline-studio.git
cd cutline-studio

uv sync --frozen --python 3.12 --extra whisper
uv run --frozen --extra whisper uvicorn cutline.api:app --host 127.0.0.1 --port 8765
```

Open **[http://127.0.0.1:8765](http://127.0.0.1:8765)**, choose **Generate edit**, and try the included sample. Upload a supported video to analyze your own footage. Whisper downloads its configured model on first use.

> **Just exploring?** The sample uses a bundled reference transcript, so you can test the editing flow without waiting for Whisper transcription.

### Run with Docker

```sh
docker build -t cutline-studio .
docker run --rm -p 127.0.0.1:8765:8000 -v cutline-data:/app/.cutline cutline-studio
```

Open [http://127.0.0.1:8765](http://127.0.0.1:8765). The named volume preserves jobs and local retrieval data between runs.

## 🎬 How it works

```mermaid
flowchart LR
    Browser[Studio workspace] <--> API[FastAPI]
    API --> Queue[(SQLite job queue)]
    Queue --> Worker[Background worker]
    Worker --> Vision[OpenCV scenes and motion]
    Worker --> Sound[Librosa audio features]
    Worker --> Speech[Whisper timestamps]
    Vision --> Evidence[Timed source evidence]
    Sound --> Evidence
    Speech --> Evidence
    Evidence --> Retrieval[RAG context]
    Retrieval --> Planner[Local ranker or LLM planner]
    Evidence --> Planner
    Planner --> Validate[Validate IDs, order and duration]
    Validate --> Render[FFmpeg render]
    Render --> Artifacts[MP4 · SRT · JSON]
    Artifacts --> Browser
```

1. **Analyze** — Detect scene boundaries and motion, inspect audio energy and tempo, and transcribe speech when available.
2. **Build evidence** — Split scenes into timed candidates and associate them with speech and audio signals.
3. **Plan** — Rank candidates locally, optionally ask a configured LLM to choose among them, and retrieve relevant editing context.
4. **Validate** — Reject unknown or duplicate candidate IDs, overlapping source ranges, invalid music choices, and cuts outside the duration budget.
5. **Render** — Assemble the edit in source order, map speech captions to the output timeline, and export with FFmpeg.
6. **Review** — Explore the source, transcript, selected clips, and downloadable artifacts in the studio.

## 🧠 AI planning, RAG & agents

### LLM planning

The deterministic planner is the default and needs no model credentials. To enable LLM planning, create a local `.env` file or set environment variables:

```dotenv
OPENAI_API_KEY=your-key
CUTLINE_LLM_MODEL=gpt-4o-mini
```

Cutline uses an OpenAI-compatible Chat Completions endpoint with structured output and strict validation. For a compatible local endpoint, configure its base URL and model instead:

```dotenv
CUTLINE_LLM_BASE_URL=http://127.0.0.1:11434/v1
CUTLINE_LLM_MODEL=qwen2.5:7b
CUTLINE_LLM_FORMAT=json_object
```

Use `CUTLINE_LLM_API_KEY` when the endpoint requires a token. `CUTLINE_LLM_FORMAT` accepts `json_schema` or `json_object`. If the service is unavailable or returns an invalid decision, Cutline records the fallback reason and uses local planning.

### Retrieval-augmented generation

RAG adds useful editing context without replacing the evidence extracted from the current footage:

| Retrieved knowledge | How it helps |
|:--|:--|
| **Editing playbooks** | Guidance tuned for cinematic, energetic, and minimal cuts |
| **Transcript chunks** | Timed speech excerpts relevant to the current edit |
| **Completed edit memory** | Past selection patterns and reasons to inform later jobs |

The store is local SQLite data in `CUTLINE_DATA_DIR`. Lexical retrieval is enabled by default and requires no embedding service. Retrieved context informs the LLM planning path; deterministic local planning remains the fallback. Optional semantic retrieval calls an OpenAI-compatible `/embeddings` endpoint:

```dotenv
CUTLINE_RAG_ENABLED=true
CUTLINE_RAG_EMBEDDINGS=false
# Set to an embedding model supported by your endpoint.
# If omitted, the configured LLM model name is used.
CUTLINE_RAG_EMBEDDING_MODEL=text-embedding-3-small
```

Set `CUTLINE_RAG_ENABLED=false` to turn retrieval off. If embedding requests fail, retrieval logs a warning and falls back to lexical matching. Embedding support requires your configured endpoint to expose `/embeddings`; the default lexical mode does not.

### Agentic orchestration

Agentic mode is optional and disabled by default. It runs candidate plans through a critic loop, scores quality signals, and keeps the best attempt. The v1 mode also retrieves context and injects critic feedback into retries.

```dotenv
CUTLINE_AGENTIC_ENABLED=true
CUTLINE_AGENTIC_MODE=mvp
CUTLINE_AGENTIC_MAX_ITERATIONS=2
```

| Mode | Workflow | Practical starting point |
|:--|:--|:--|
| `mvp` | Planner → critic → optional retry | 2 iterations |
| `v1` | Retriever → guided planner → critic feedback/retry | 4 iterations |

The critic considers duration fit, speech coverage, scene diversity, and caption coverage. Agent runs produce an `agentic-report.json` trace with attempt metrics and the selected iteration. More iterations may increase latency and LLM usage.

## 🛠️ Configuration

All settings can be supplied as environment variables or in a local `.env` file. See [.env.example](.env.example) for the full list.

| Setting | Default | Purpose |
|:--|:--|:--|
| `CUTLINE_DATA_DIR` | `.cutline` | Local job database, media, and RAG store |
| `CUTLINE_MAX_UPLOAD_MB` | `250` | Maximum upload size |
| `CUTLINE_MAX_VIDEO_SECONDS` | `600` | Maximum source duration |
| `CUTLINE_WHISPER_MODEL` | `base` | Faster-Whisper model |
| `CUTLINE_WHISPER_DEVICE` | `cpu` | Whisper device |
| `CUTLINE_WHISPER_COMPUTE_TYPE` | `int8` | Whisper compute type |
| `CUTLINE_LLM_MODEL` | `gpt-4o-mini` | Chat model (used only when an LLM endpoint is configured) |
| `CUTLINE_LLM_BASE_URL` | OpenAI URL when an API key is set | OpenAI-compatible API base |
| `CUTLINE_LLM_API_KEY` | — | Provider token; `OPENAI_API_KEY` is also supported |
| `CUTLINE_LLM_FORMAT` | `json_schema` | Structured response format |
| `CUTLINE_RAG_ENABLED` | `true` | Enable local retrieval |
| `CUTLINE_RAG_EMBEDDINGS` | `false` | Use endpoint-based embeddings |
| `CUTLINE_AGENTIC_ENABLED` | `false` | Enable planner/critic orchestration |
| `CUTLINE_AGENTIC_MODE` | `mvp` | Agent workflow: `mvp` or `v1` |
| `CUTLINE_AGENTIC_MAX_ITERATIONS` | `2` | Maximum planning attempts |

## 📡 API & artifacts

| Endpoint | What it does |
|:--|:--|
| `GET /api/status` | Reports FFmpeg availability, planner configuration, agent mode, and upload limits |
| `GET /api/jobs` | Lists recent jobs |
| `POST /api/jobs` | Queues a sample or video upload with edit options |
| `GET /api/jobs/{id}` | Returns job status, progress, errors, and metrics |
| `GET /api/jobs/{id}/files/{name}` | Downloads a completed job artifact |

Completed jobs can provide:

- `edit.mp4` — rendered highlight reel
- `captions.srt` — timed subtitles
- `plan.json` — selected clips with source/output timestamps and reasons
- `analysis.json` — source media, scene, audio, and speech evidence
- `agentic-report.json` — attempt trace when agentic mode ran
- `scene-001.jpg`, etc. — detected-scene thumbnails
- `source` — original upload (not available for the bundled sample)

## 🧰 Development & checks

Install development dependencies:

```sh
uv sync --frozen --python 3.12 --all-groups
```

Run the CI baseline:

```sh
uv run --frozen ruff check .
uv run --frozen ruff format --check .
uv run --frozen pytest -q --cov=cutline --cov-report=term-missing --cov-fail-under=85
uv run --frozen python -m evals.run
```

Optional browser, speech, and configured-model checks:

```sh
uv run --frozen playwright install chromium
uv run --frozen --extra whisper pytest -q -m 'browser or whisper'
uv run --frozen --extra whisper pytest -q -m llm
uv run --frozen python -m evals.run --llm
```

The LLM-marked test and `evals.run --llm` require a configured chat endpoint. CI runs lint, formatting, coverage-gated tests, planner evaluations, and browser tests on pull requests.

For the latest recorded verification details, see [docs/verification.md](docs/verification.md). The demo media provenance is documented in [docs/demo-assets.md](docs/demo-assets.md).

## 🔒 Privacy & practical notes

- Video, audio, and thumbnails remain in the local job directory; the chat model receives structured evidence and transcript excerpts, not the source video.
- With semantic RAG enabled, text being embedded is sent to the configured embeddings endpoint. Keep provider credentials in your environment, never in source control.
- The app is designed for local, single-user use; run one server process per data directory.
- Browser video preview depends on browser codec support. FFmpeg handles the final export.
- Speech transcription is optional; the demo uses its bundled reference transcript.
- Source tempo is an estimate and can be unreliable for speech-only audio.

## 🗂️ Project map

| Path | Responsibility |
|:--|:--|
| `cutline/static/` | Browser studio and bundled demo media |
| `cutline/api.py` | FastAPI routes and upload validation |
| `cutline/jobs.py` | SQLite job queue and background worker |
| `cutline/analysis.py` | Scene, audio, and speech analysis |
| `cutline/planner.py` | Candidate ranking, LLM decisions, and plan validation |
| `cutline/rag.py` | Local retrieval store and optional embeddings |
| `cutline/agent.py` | MVP and v1 planner/critic orchestration |
| `cutline/render.py` | FFmpeg editing, captions, and export |
| `tests/` | Unit, integration, browser, and agent tests |
| `evals/` | Hand-labeled planner evaluation cases |
| `docs/` | Workflow, demo, and verification references |

---

<div align="center">

**Make the cut. Keep the evidence.**

[Back to top](#cutline-studio)

</div>
