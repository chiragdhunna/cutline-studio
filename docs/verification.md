# Verification

## Current studio review

The review covered the code after the RAG, test coverage, and agentic workflow updates. It ran on Windows with Python 3.12, FFmpeg 8.0.1, Chromium, and CPU builds of faster-whisper and llama.cpp.

| Check | Result |
| --- | --- |
| Ruff lint and format | Passed |
| Baseline suite | 36 passed, 88.68% line coverage against an 85% gate |
| Chromium and Whisper | 3 passed, including desktop, mobile, and live `base` transcription |
| Live model integration | 1 passed, uploading through Whisper, local Qwen, and FFmpeg |
| Planner evaluations | 3/3 fixtures passed for both the local ranker and Qwen |
| Gallery upload | Whisper → local Qwen with retrieval and V1 criticism → FFmpeg export |

The gallery’s Energetic run retrieved three context items and scored 0.873 against the V1 threshold of 0.74. It produced a 720 × 720 H.264/AAC clip with two highlights, four caption cues, and a generated music bed. An earlier Cinematic run with the same small CPU model hit the provider read timeout and produced an export using the local fallback. [Current edit](readme/alpine-descent-edit.mp4) · [Plan](readme/edit-plan.json) · [Agent report](readme/agentic-report.json)

## Original example and baseline

The original non-agentic example used the `base` Whisper model and Qwen2.5-1.5B-Instruct Q4_K_M. All 19 tests in that earlier suite passed.

### Automated checks

| Check | Coverage |
| --- | --- |
| Lint, format and syntax | Ruff, the uv lockfile, and JavaScript syntax |
| API and pipeline | Upload validation, queue recovery, scene detection, captions, music, MP4 playback and range requests, silent portrait rendering |
| Browser | Desktop sample-to-download workflow, history, timeline seeking, evidence tabs, and mobile layout and controls |
| Live Whisper | Timestamped speech from the sample narration |
| Live LLM | Uploaded video through Whisper, Qwen, and FFmpeg with square export |

The live upload produced a 720 × 720 H.264/AAC clip with a music mix and burned-in captions. FFprobe reported 14.1 seconds of video. [Export](example-edit.mp4) · [Plan with source and output timestamps](example-plan.json)

### Planner evaluation

All three fixtures passed the release gates in both modes. Every selected cut matched a known candidate, and all captions matched source evidence. The local baseline selected 15 seconds in each case. Qwen selected 10 seconds from the 15-second target in each case.

| Fixture | Local scene recall | Qwen scene recall |
| --- | ---: | ---: |
| Interview with pauses | 3/3 | 2/3 |
| Silent sports recap | 3/3 | 2/3 |
| Embedded instructions | 2/2 | 2/2 |

The provider contract is tested with HTTP fixtures. The container build and hosted OpenAI endpoint are outside this test run.
