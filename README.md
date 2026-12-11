<div align="center">
  <img src="cutline/static/icon.svg" alt="" width="58" height="58">
  <h1>Cutline Studio</h1>
  <p><strong>Turn raw footage into a highlight reel you can inspect, explain, and share.</strong></p>
  <p>AI-assisted video editing with timestamped evidence, a local workflow, and an optional planner–critic loop.</p>
</div>

<p align="center">
  <a href="https://github.com/chiragdhunna/cutline-studio/actions/workflows/ci.yml"><img src="https://github.com/chiragdhunna/cutline-studio/actions/workflows/ci.yml/badge.svg?branch=main" alt="Cutline CI status"></a>
</p>

<p align="center">
  <a href="#quick-start"><strong>Quick start</strong></a> · <a href="#demo-gallery">Demo &amp; downloads</a> · <a href="#how-it-works">How it works</a> · <a href="#configure-the-planner">Configure AI</a> · <a href="#development-and-testing">Run tests</a>
</p>

![Cutline Studio with the Alpine Descent preview, detected scenes, waveform, and edit controls](docs/studio.png)

## Demo gallery

<p align="center">
  <a href="https://github.com/chiragdhunna/cutline-studio/releases/download/demo-v1/alpine-descent-edit.mp4"><img src="docs/readme/export-preview.gif" width="320" alt="Animated preview of Climbing Silence, a captioned edit of a cyclist on a mountain road"></a><br>
  <strong>Climbing Silence</strong><br>
  14.1 seconds · 720 × 720 · Captions and music
</p>

<p align="center">
  <a href="https://github.com/chiragdhunna/cutline-studio/releases/download/demo-v1/alpine-descent-edit.mp4"><strong>↓ Download finished edit</strong></a> · <a href="https://github.com/chiragdhunna/cutline-studio/releases/download/demo-v1/alpine-descent.mp4">↓ Download raw footage</a> · <a href="https://github.com/chiragdhunna/cutline-studio/releases/tag/demo-v1">GitHub Release</a>
</p>

The 28-second **Alpine Descent** source went through Whisper transcription, local Qwen planning with retrieval, the V1 critic, and FFmpeg export. [Edit plan](docs/readme/edit-plan.json) · [V1 report](docs/readme/agentic-report.json)

## Quick start

Install **uv** and **FFmpeg**. Make sure `ffmpeg` and `ffprobe` are on `PATH`, and use an FFmpeg build with `libx264` and `libass` for MP4 encoding and burned-in captions. uv can install Python 3.12 for you. [uv installation](https://docs.astral.sh/uv/getting-started/installation/) · [FFmpeg downloads](https://ffmpeg.org/download.html)

```sh
git clone https://github.com/chiragdhunna/cutline-studio.git
cd cutline-studio
uv sync --frozen --python 3.12
uv run --frozen uvicorn cutline.api:app --host 127.0.0.1 --port 8765
```

Open the studio and select **Generate edit** with the bundled sample. You can try the full edit and export flow with the local planner and the sample’s reference transcript. The sample requires zero model downloads or API keys. [Open the local studio](http://127.0.0.1:8765/)

### Use your own footage

Install the Whisper extra, then restart the server. The default `base` model downloads on the first upload that reaches transcription, and inference runs locally. [Faster Whisper](https://github.com/SYSTRAN/faster-whisper)

```sh
uv sync --frozen --python 3.12 --extra whisper
uv run --frozen --extra whisper uvicorn cutline.api:app --host 127.0.0.1 --port 8765
```

1. Click **Upload video** or drop a video onto the preview. The default limits are **250 MB** and **10 minutes**. Accepted extensions are MP4, MOV, M4V, WebM, MKV, and AVI.
2. Choose a **15, 30, or 60 second target** and **Cinematic**, **Energetic**, or **Minimal** direction. Selected source cuts determine the exact export length.
3. Choose **16:9** (960 × 540), **9:16** (540 × 960), or **1:1** (720 × 720). Turn on captions or music matching as needed and select **Generate edit**.
4. Review the result, download the files you need, or reopen the job from **Recent edits**.

## Review an edit

Use the source timeline to seek between detected scenes. After a job completes, **Highlights** shows why each cut was selected and links source timings to the edited video. **Transcript** jumps to the original speech. **Details** shows the planner, transcription source, music, processing times, and agent score when enabled.

![Completed edit with the Qwen model, V1 agent score, Whisper transcription, music selection, and stage timings](docs/readme/edit-review.png)

| Artifact | What it contains |
| --- | --- |
| `edit.mp4` | H.264 video and AAC audio, with optional burned-in captions and a generated music bed mixed under speech. |
| `captions.srt` | Caption text and timings on the **output** timeline. The studio offers the SRT link when the edit has captions. |
| `plan.json` | Source and output ranges, evidence IDs, editing reasons, music selection, model provenance, and fallback reason when applicable. |
| `analysis.json` | Scene boundaries and motion, timed speech, source audio features, and analysis warnings. |
| `agentic-report.json` | Per-attempt metrics, feedback, and the selected iteration. Available through the artifact API when agent mode is enabled. |

## How it works

### From upload to export

[![Pipeline diagram showing job intake, the SQLite queue, scene, audio, and speech evidence, candidate building, planning, FFmpeg, and the downloadable artifacts](docs/readme/editing-pipeline.svg)](docs/readme/editing-pipeline.svg)

The worker records job progress in SQLite and requeues interrupted jobs at startup. Completed edit summaries go into the local retrieval index, and the browser review uses the same evidence files that the API serves. [Original workflow sketch](docs/input-workflow.svg)

### Inside the planner

[![Planner diagram showing the local draft, optional retrieval and LLM, fallback, timeline validation, and the critic retry loop](docs/readme/planner-decisions.svg)](docs/readme/planner-decisions.svg)

Solid arrows trace the primary route. Dotted arrows show model context, fallback, and retries. In V1 mode, retrieved context can guide the model, and critic feedback can guide the next attempt. [Planning configuration](#configure-the-planner)

<details>
<summary>Read the text walkthrough</summary>

1. **Analyze.** OpenCV samples frames for scene boundaries and motion. Librosa estimates tempo from audio onsets, and the pipeline measures waveform peaks and energy. Whisper supplies timed speech and word boundaries for uploads. Tempo is an estimate and is less reliable with speech alone.
2. **Build a draft.** Cutline builds source-timed candidates with scene IDs, speech IDs, motion, and energy. A deterministic ranker creates the first draft from the edit brief and these signals.
3. **Constrain the model.** When configured, the LLM reviews the draft and picks from known candidate and music IDs. Validation checks eligible IDs, uniqueness, duration, and overlap. Cutline restores source chronology and uses the local draft if the model is unavailable or returns an invalid plan.
4. **Render the edit.** Captions come from the source transcript and are remapped to the output timeline. FFmpeg joins the selected ranges, center-crops to the output size, applies optional subtitles, and ducks the music bed under the source audio.

</details>

## Configure the planner

Copy `.env.example` to `.env`, edit the settings, and restart the server. Use `cp .env.example .env` in a POSIX shell or `Copy-Item .env.example .env` in PowerShell. `.env` is ignored by Git. [Configuration template](.env.example)

### Local ranker, OpenAI, or a local LLM

| Setup | Configuration |
| --- | --- |
| **Deterministic local planner** | Leave the provider URL and API keys unset. The model path is optional. |
| **OpenAI** | Set `OPENAI_API_KEY`. The bundled default model name is `gpt-4o-mini`. Override it through `CUTLINE_LLM_MODEL` if needed. |
| **OpenAI-compatible endpoint** | Set `CUTLINE_LLM_BASE_URL` to its `/v1` URL and `CUTLINE_LLM_MODEL` to its model name. Set `CUTLINE_LLM_API_KEY` if that server requires a token. |

The planner calls `/chat/completions`. It requests `json_schema` output by default. Set `CUTLINE_LLM_FORMAT=json_object` for a server with JSON mode, such as the Ollama setup in the environment template. Both modes use the same application-side validation. [Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs)

This llama.cpp command starts the local model used for the gallery. Run it in a separate terminal with `llama-server` available. The model downloads on first use. [Qwen GGUF model card](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF)

```sh
llama-server -hf Qwen/Qwen2.5-1.5B-Instruct-GGUF:Q4_K_M --alias qwen2.5-1.5b --host 127.0.0.1 --port 18081 -c 8192 --parallel 1
```

```dotenv
CUTLINE_LLM_BASE_URL=http://127.0.0.1:18081/v1
CUTLINE_LLM_MODEL=qwen2.5-1.5b
CUTLINE_LLM_FORMAT=json_schema
```

### Retrieval and edit memory

With an LLM configured, local retrieval enriches the planning request with the built-in playbooks, timestamped transcript chunks, and summaries of completed edits. Lexical ranking is the default. Optional embeddings add cosine similarity through the configured provider’s `/embeddings` endpoint, with lexical fallback if that endpoint fails.

| Setting | Default | Behavior |
| --- | --- | --- |
| `CUTLINE_RAG_ENABLED` | `true` | Adds retrieved context to the LLM planner. |
| `CUTLINE_RAG_EMBEDDINGS` | `false` | Enables semantic reranking with provider embeddings. |
| `CUTLINE_RAG_EMBEDDING_MODEL` | Empty | Set this to a model that supports embeddings. An empty value uses the configured chat model name. |

### Agentic planning

The agent runs the same validated planner inside a bounded retry loop. Enable it with the settings below. The agent works with either the deterministic ranker or a configured LLM. V1 feeds retrieval guidance and critic notes into model requests when those features are configured.

```dotenv
CUTLINE_AGENTIC_ENABLED=true
CUTLINE_AGENTIC_MODE=v1
CUTLINE_AGENTIC_MAX_ITERATIONS=4
```

| Mode | Behavior | Default budget | Score threshold |
| --- | --- | ---: | ---: |
| Off | One planning pass. | 1 pass | — |
| `mvp` | Planner and critic. A retry can try a different creative tone. | 2 attempts | 0.66 |
| `v1` | Adds a retriever and carries critic feedback into later LLM attempts. | 4 attempts | 0.74 |

The critic scores duration fit, coverage of detected speech, scene diversity, and caption density. It stops at the first passing attempt. If every attempt falls below the threshold, the worker renders the highest-scoring valid plan and records the score and pass state. The score is a heuristic for these signals. More attempts can increase latency and hosted model usage. [Example agent report](docs/readme/agentic-report.json)

The table reflects code defaults when `CUTLINE_AGENTIC_MAX_ITERATIONS` is absent. The environment template includes an explicit budget of `2`. Set it to `4` to match the V1 gallery. [Agent implementation](cutline/agent.py)

<details>
<summary>Media and storage settings</summary>

| Setting | Default | Use |
| --- | --- | --- |
| `CUTLINE_DATA_DIR` | `.cutline` | Job artifacts and local databases. |
| `CUTLINE_MAX_UPLOAD_MB` | `250` | Upload size limit. |
| `CUTLINE_MAX_VIDEO_SECONDS` | `600` | Source duration limit in seconds. |
| `CUTLINE_WHISPER_MODEL` | `base` | Name or path of the faster-whisper model. |
| `CUTLINE_WHISPER_DEVICE` | `cpu` | Device supplied to faster-whisper. |
| `CUTLINE_WHISPER_COMPUTE_TYPE` | `int8` | Inference compute type supplied to faster-whisper. |

</details>

## API and local storage

The interactive API docs are available while the app is running. [Open Swagger UI](http://127.0.0.1:8765/docs)

| Method | Route | Use |
| --- | --- | --- |
| `GET` | `/api/status` | Check FFmpeg, planner and agent configuration, and input limits. |
| `POST` | `/api/jobs` | Submit multipart `video` or `sample=true` plus edit options. Returns HTTP `202` and a job ID. |
| `GET` | `/api/jobs` | List up to 20 recent jobs. |
| `GET` | `/api/jobs/{id}` | Poll status, progress stage, errors, and metrics. |
| `GET` | `/api/jobs/{id}/files/{name}` | Read a completed job’s artifact. Use `?download=true` for named attachments. |

```sh
# Start a sample job and copy its id from the JSON response.
curl -fsS -F "sample=true" -F "duration=15" -F "aspect=landscape" http://127.0.0.1:8765/api/jobs

# Replace JOB_ID with the returned id and wait for status to become completed.
curl -fsS http://127.0.0.1:8765/api/jobs/JOB_ID
curl -fsS -o edit.mp4 http://127.0.0.1:8765/api/jobs/JOB_ID/files/edit.mp4
```

On Windows PowerShell, use `curl.exe` if `curl` resolves to a PowerShell alias.

By default, `.cutline/` holds `jobs.sqlite3`, `rag.sqlite3`, and a directory per job for the source and outputs. `CUTLINE_DATA_DIR` sets the location. Use a separate data directory for unrelated collections and one server process per directory. Cutline is designed for a single user on loopback.

Raw video, audio, and thumbnails stay with the worker. A hosted planner receives transcript excerpts, edit settings, numerical features, and any retrieved context, including relevant text from earlier jobs in the same data directory. An enabled hosted embeddings endpoint can receive indexed text and retrieval queries. Disabling RAG stops planner retrieval. The worker still initializes the local index and records completed-edit summaries.

## Container

```sh
docker build -t cutline-studio .
docker run --rm -p 127.0.0.1:8765:8000 -v cutline-data:/app/.cutline cutline-studio
```

The image includes FFmpeg and the Whisper dependencies. The named volume retains jobs and their artifacts between runs. Pass `--env-file .env` before the image name for provider and agent settings. A model endpoint on the host must use an address reachable from inside the container. [Dockerfile](Dockerfile)

## Development and testing

Run the same baseline checks used by CI. They cover the media pipeline, API, job recovery, RAG, agent behavior, and planning rules. The verified Ubuntu workflow gates baseline coverage at **85%** and runs the Chromium workflows in a separate step. [CI workflow](.github/workflows/ci.yml)

```sh
uv sync --frozen --python 3.12
uv run --frozen ruff check .
uv run --frozen ruff format --check .
uv run --frozen pytest -q --cov=cutline --cov-report=term-missing --cov-fail-under=85
uv run --frozen python -m evals.run
uv run --frozen playwright install chromium
uv run --frozen pytest -q -m browser
```

For model checks, install the `whisper` extra and configure an OpenAI-compatible endpoint before running the last two commands. The evaluation fixtures track valid source cuts, caption grounding, duration fit, and recall of hand-labeled scenes. [Evaluation fixtures](evals/cases.json) · [Verification results](docs/verification.md)

```sh
uv sync --frozen --python 3.12 --extra whisper
uv run --frozen --extra whisper pytest -q -m whisper
uv run --frozen --extra whisper pytest -q -m llm
uv run --frozen python -m evals.run --llm
```

### Repository map

| Path | Responsibility |
| --- | --- |
| `cutline/api.py`, `cutline/jobs.py` | Uploads, artifact API, job queue, and the worker lifecycle. |
| `cutline/analysis.py`, `cutline/media.py` | Media probing, scene detection, audio analysis, and transcription. |
| `cutline/planner.py`, `cutline/rag.py`, `cutline/agent.py` | Candidate selection, retrieval, model validation, and iterative review. |
| `cutline/render.py`, `cutline/music.py` | Media assembly, subtitles, and generated soundtrack beds. |
| `cutline/static/` | Browser workspace and bundled sample. |
| `tests/`, `evals/`, `docs/` | Automated verification, planner fixtures, and demo evidence. |

### Troubleshooting

| Symptom | What to check |
| --- | --- |
| **Setup needed** or render failure | Check `ffmpeg -version` and `ffprobe -version`. For caption renders, confirm your FFmpeg build includes the `subtitles` filter and `libass`. |
| Uploaded source plays in FFmpeg but fails in the browser preview | Browser decoding depends on the codec. Try an H.264/AAC MP4 for preview, or generate the edit and preview the rendered MP4. |
| An upload has no captions | Install the `whisper` extra, check the model setup, and look at **Details** for transcription warnings. Silent and music-only footage may yield no speech. |
| A configured LLM still shows a local plan | Inspect **Details** or `fallback_reason` in `plan.json`. Check the model name, base URL, key, response format, and whether the response passed validation. |

The bundled sample uses generated cycling stills and synthesized narration. [Sample provenance](docs/demo-assets.md) · [Back to top](#cutline-studio)
