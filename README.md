# Cutline Studio

Cutline turns raw footage into a captioned highlight reel. Choose a target length, aspect ratio, and creative direction, then inspect the evidence behind each selected clip and download the finished edit. [Original workflow diagram](docs/input-workflow.svg)

![Cutline Studio showing the sample preview, source timeline and edit settings](docs/studio.png)

The included example is a 14.1-second square edit generated from the sample uploaded as raw footage. [Play the export](docs/example-edit.mp4) · [Inspect the Qwen edit plan](docs/example-plan.json)

## Run locally

Install uv and FFmpeg. Put `ffmpeg` and `ffprobe` on `PATH` and use a build with `libx264` and `libass` for H.264 and burned-in captions. [uv](https://docs.astral.sh/uv/) · [FFmpeg](https://ffmpeg.org/download.html)

```sh
uv sync --frozen --python 3.12 --extra whisper
uv run --frozen --extra whisper uvicorn cutline.api:app --host 127.0.0.1 --port 8765
```

Open [the studio](http://127.0.0.1:8765) and select **Generate edit** to try the included 28-second sample. The sample uses a reference transcript. Upload an MP4, MOV, M4V, WebM, MKV, or AVI to run Whisper on your own footage. Whisper downloads the configured model on first use. Change models, input limits, and the data directory through [.env.example](.env.example).

### Enable LLM planning

Cutline starts with a deterministic planner. To use OpenAI, put `OPENAI_API_KEY` in the environment or a local `.env` file. `CUTLINE_LLM_MODEL` defaults to `gpt-4o-mini`. The adapter uses the Chat Completions API with a strict schema. [OpenAI Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs)

For a local model, run an OpenAI-compatible server and configure its model name and `/v1` base URL. This example uses Qwen on llama.cpp. [Qwen model card and setup](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF)

```sh
llama-server -hf Qwen/Qwen2.5-1.5B-Instruct-GGUF:Q4_K_M --alias qwen2.5-1.5b --host 127.0.0.1 --port 18081 -c 8192 --parallel 1
```

```dotenv
CUTLINE_LLM_BASE_URL=http://127.0.0.1:18081/v1
CUTLINE_LLM_MODEL=qwen2.5-1.5b
CUTLINE_LLM_FORMAT=json_schema
```

Use `CUTLINE_LLM_API_KEY` if your server requires a token. If a compatible endpoint supports JSON mode only, set `CUTLINE_LLM_FORMAT=json_object`. Cutline validates the response in both modes and records why it switched to local planning when the model response or service fails.

### Container

```sh
docker build -t cutline-studio .
docker run --rm -p 127.0.0.1:8765:8000 -v cutline-data:/app/.cutline cutline-studio
```

## Architecture

```mermaid
flowchart LR
    UI[Browser workspace] --> API[FastAPI upload and jobs API]
    API --> DB[(SQLite job queue)]
    DB --> Worker[Media worker]
    Worker --> CV[OpenCV scene boundaries and motion]
    Worker --> ASR[Whisper word timings]
    Worker --> Audio[Librosa onset and tempo]
    CV --> Evidence[Timed candidates]
    ASR --> Evidence
    Audio --> Evidence
    Evidence --> Plan[LLM or local ranker]
    Plan --> Rules[Validate source IDs and duration]
    Rules --> Render[FFmpeg export]
    Render --> Files[MP4, SRT, and JSON evidence]
    Files --> UI
```

- **Multimodal evidence.** OpenCV finds visual cuts and measures motion. Whisper links speech to timestamps. Librosa estimates tempo from audio onsets, alongside per-second RMS energy and a waveform for the source timeline. [Faster Whisper](https://github.com/SYSTRAN/faster-whisper) · [Librosa beat tracking](https://librosa.org/doc/latest/generated/librosa.beat.beat_track.html)
- **Controlled LLM decisions.** The model reviews a draft ranked from source evidence, then chooses supplied candidate IDs and a track from a fixed catalog. Validation rejects unknown or duplicate IDs, source overlaps, invalid music selections, and out-of-budget cuts. The renderer preserves source chronology and remaps transcribed speech to the output timeline independently of the LLM.
- **Reproducible rendering.** FFmpeg cuts and assembles the source, center-crops for landscape, portrait, or square output, burns in captions, and lowers music under narration. A small procedural music catalog ships with the renderer.
- **Evidence and observability.** The workspace shows processing stages, source scenes, transcript, selected clips, and model or fallback provenance. The job record holds stage times. Downloadable artifacts preserve source and output timestamps and evidence IDs. A restart requeues interrupted jobs.
- **Local RAG.** SQLite stores three retrieval corpora: editing playbooks, transcript chunks for the current and earlier jobs, and successful completed-edit memories. Lexical retrieval works by default. An OpenAI-compatible `/embeddings` endpoint can optionally provide semantic ranking. Retrieved context is supplementary; the planner must still choose IDs and timestamps from direct source evidence.

The LLM endpoint receives relevant transcript excerpts, scene timings, audio features, and the edit brief. Video, source audio, and thumbnails stay in the job directory. Use one server process per data directory. The workspace and artifacts are intended for local, single-user use. Browser preview depends on browser codec support, while FFmpeg handles rendering. Source tempo is an estimate and can be unreliable for speech-only audio.

RAG is configured in the environment:

```dotenv
CUTLINE_RAG_ENABLED=true
CUTLINE_RAG_EMBEDDINGS=false
# CUTLINE_RAG_EMBEDDING_MODEL=text-embedding-model
```

The RAG store is written to `jobs.sqlite3` and `rag.sqlite3` under `CUTLINE_DATA_DIR`. Playbooks are initialized automatically. Transcript chunks and completed edit plans are indexed as jobs run. Set `CUTLINE_RAG_ENABLED=false` to disable retrieval; setting `CUTLINE_RAG_EMBEDDINGS=true` requires the configured LLM base URL to expose an embeddings endpoint.

## Verification

```sh
uv run --frozen ruff check .
uv run --frozen ruff format --check .
uv run --frozen pytest -q
uv run --frozen python -m evals.run
uv run --frozen playwright install chromium
uv run --frozen --extra whisper pytest -q -m 'browser or whisper'
uv run --frozen --extra whisper pytest -q -m llm
uv run --frozen python -m evals.run --llm
```

The last two commands require a configured model endpoint. The [evaluation fixtures](evals/cases.json) cover pauses in an interview, silent sports footage, and instructions embedded inside transcript text. The checks measure recall of labeled scenes, duration coverage, grounded captions, and valid cut selection. These fixtures cover regressions in the planner. [Verification results](docs/verification.md)

The demo uses generated stills assembled into a narrated video. [Sample asset provenance](docs/demo-assets.md)
