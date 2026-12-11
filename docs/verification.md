# Verification

All 19 automated tests passed on Windows with Python 3.12, FFmpeg 8.0.1, Chromium, and the CPU builds of faster-whisper and llama.cpp. The live-model checks used the `base` Whisper model and Qwen2.5-1.5B-Instruct Q4_K_M.

## Automated checks

| Check | Coverage |
| --- | --- |
| Lint, format and syntax | Ruff, the uv lockfile, and JavaScript syntax |
| API and pipeline | Upload validation, queue recovery, scene detection, captions, music, MP4 playback and range requests, silent portrait rendering |
| Browser | Desktop sample-to-download workflow, history, timeline seeking, evidence tabs, and mobile layout and controls |
| Live Whisper | Timestamped speech from the sample narration |
| Live LLM | Uploaded video through Whisper, Qwen, and FFmpeg with square export |

The live upload produced a 720 × 720 H.264/AAC clip with a music mix and burned-in captions. FFprobe reported 14.1 seconds of video. [Export](example-edit.mp4) · [Plan with source and output timestamps](example-plan.json)

## Planner evaluation

All three fixtures passed the release gates in both modes. Every selected cut matched a known candidate, and all captions matched source evidence. The local baseline selected 15 seconds in each case. Qwen selected 10 seconds from the 15-second target in each case.

| Fixture | Local scene recall | Qwen scene recall |
| --- | ---: | ---: |
| Interview with pauses | 3/3 | 2/3 |
| Silent sports recap | 3/3 | 2/3 |
| Embedded instructions | 2/2 | 2/2 |

The provider contract is tested with HTTP fixtures. The container build and hosted OpenAI endpoint are outside this test run.
