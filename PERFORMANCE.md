# Performance & Hardware Optimization

## Target Hardware Profile

- Windows 11 laptop
- Intel Core i5
- 16 GB System RAM
- NVIDIA RTX 3050 (4 GB VRAM)

## Optimization Architecture

1. **Deterministic First**: Common time, CPU/RAM metrics, volume, window actions, calculator arithmetic, folder opening, app launching, and YouTube compound searches resolve in Python without waking any LLM.
2. **Sub-millisecond Local Writing Checks**: `tools/writing.py:local_quick_fix()` handles common English capitalization, typos, and punctuation deterministically before/without invoking Ollama. Results from both local and Ollama suggestions are cached in an LRU cache.
3. **RAM-Aware Model Routing (`providers/models.py`)**: Reads benchmark measurements (`data/model-benchmark.json`) and live `psutil.virtual_memory().available`. Auto uses Qwen 3 8B for normal text tasks and Qwen 3 4B for small language tasks. Vision discovery skips Inkling in normal mode. `gpt-oss:20b` is excluded from automatic routing on 16 GB hardware.
4. **CPU Whisper + Scene-Graph GPU QML**: `faster-whisper` runs CPU INT8 on demand (`compute_type="int8"`) to leave RTX 3050 VRAM free for Ollama, while Qt Quick animates Canvas gradients and transforms on the GPU with animations halted when dormant.

## Current local measurements

See [the benchmark log](docs/BENCHMARK_RESULTS.md) for all context sizes, failures, raw timings, quality checks and reproduction steps. The [audit](docs/PERFORMANCE_AUDIT.md) separates evidence from hypotheses.

The original short RAM question never returned content during two guarded 9B runs of 54.29 and 58.77 seconds. With automatic routing the same question completed on 4B in 9.67 seconds cold and a median 1.96 seconds warm. With 8B already loaded, Auto reused it and returned text after 0.51 seconds. A warm 8B transformer explanation with PDF began at 0.45 seconds and completed at 101.17 seconds. The separate existing-answer export took 0.44 seconds with zero model calls. These are backend timings. The initial GPU memory allocation, other running applications, prompt and cache state affect the results.

## Historical Live Measurements (This Machine)

Measured using `.\.venv\Scripts\python.exe` against running Windows 11 desktop session + Ollama:

| Metric | Measured Value | Notes |
| --- | --- | --- |
| Cold desktop boot (`Desktop` + 4 QML views + bridge) | `176.1 ms` | Qt Quick scene init + loopback HTTP bridge |
| Warm companion activation (`activate`) | `15.4 ms` | Window reveal + initial state |
| Local deterministic writing fix | `0.51 ms` | Zero LLM invocation |
| Copilot context acquisition (UIA foreground selection) | `514.3 ms` | On-demand Win32 + UIA probe |
| Cold `qwen3:4b` first token (model cold load) | `13,018.6 ms` | Streaming completion followed in `147.8 ms` (`13,166.4 ms` total) |
| Idle JARVIS resident memory (`RSS`) | `102.0 MiB` | `1.83 GB` free host RAM / `1147 / 4096 MiB` GPU VRAM used |
| Expanded Transformers full generation (`Desktop` input -> completion) | `118.06 s` | `5,543` chars streamed end-to-end |

## Routing and OVERDRIVE

The desktop tray exposes **Activate OVERDRIVE** and **Exit OVERDRIVE**. No model is loaded at startup. Normal requests use JARVIS_MODEL (default qwen3:8b) or the Normal / Balanced override in Settings under Intelligence. Auto routes bounded spelling, date/name extraction, brief rewrites and small greetings to qwen3:4b. Complex code, plans and general conversation use normal intelligence. Explicit profiles and agent settings still apply. Override is a separate existing feature.

The registry authorizes deterministic actions before dispatch. A tool label can start a short speech cue while the handler runs. The final tool observation determines the text response. The browser checks the YouTube results URL and visible results. A search handed off to the system browser remains unverified.

The process-wide Ollama lease serializes generation across chat, tools, vision and Copilot. Activation closes admission, waits for the current lease, unloads configured Qwen or previously used models and checks /api/ps. Other resident models block activation. Inkling requires 11 GiB free RAM before loading based on the observed CPU allocation, with a 4 GiB floor for other deep models. Less than 768 MiB remaining after load or during streaming triggers cleanup. This floor catches severe pressure and cannot guarantee the model fits. Use an idle server. Other programs sharing Ollama are outside this lock. No apps are terminated.

Default deep model nikspence/inkling-2-mini:q2_k uses 8192 tokens. Larger contexts cost RAM. An empty generate request loads the model with indefinite keep-alive. READY requires completion and observed residency. Press again during initialization to request cancellation at a safe boundary. A pending server call can delay cleanup. Exit unloads Inkling, then normal inference resumes on demand. Optional post-exit prewarming requires an idle server and more than 5 GiB free. If cleanup fails, retry from the tray. After an abrupt process termination check ollama ps for a remaining model.

This community build exposes a reasoning-effort template without a declared thinking capability. The installed Qwen 4B template also opens a thinking block even on short prompts. Its free text uses the same structured answer envelope as Inkling. The adapter ignores separate thinking fields and validates a JSON final field before releasing free text. Unframed replies and known trace markers cause an error. It cannot prove the meaning of arbitrary prose in a valid field. Schema-constrained planner requests remain subject to registry validation and confirmation.

### RTX 3050 troubleshooting

On this particular laptop Flash Attention has caused CUDA shared object initialization failures. Check ollama ps, nvidia-smi, Task Manager and %LOCALAPPDATA%\Ollama\server.log. JARVIS does not start or reconfigure the server. If that failure occurs, after closing your own idle server, start a temporary PowerShell session with the following commands. Leave independently managed servers alone.

    $env:OLLAMA_FLASH_ATTENTION = "0"
    ollama serve

### Voice and diagnostics

Whisper retains its cached CPU model, PCM pre-roll, silence endpoint and confidence review. Vosk feeds frames during capture and emits partial previews. Only the completed recognition can dispatch a request. Adaptive speaks a brief cue or sentence, Always queues prose in order, and Never disables automatic speech. The explicit read-aloud action remains available. A stop invalidates the UI ticket and the playback worker discards pending speech.

Settings under Intelligence can disable performance records. Inspect performance JSON in data/logs/jarvis.log. Missing fields are unavailable. Times are milliseconds. STT capture and answer workers have separate session IDs and share the request ID on automatic submission. Model first token measures content arrival, including JSON framing. Perceived latency measures the first answer chunk queued for display. Tool metrics describe the last tool in a plan. Playback start is a software event and cannot measure acoustic onset.

Run these from the project root in PowerShell. The live run requires an idle server, loads each model twice in sequence with the second request reusing residency, and unloads benchmark models. Use --only fast, --only normal or --only deep to isolate runs. --calculator opens a real app. --voice uses the microphone and SAPI. The independent voice benchmark uses synthetic speech in memory with no playback or live dispatch. Its recording times measure processing, excluding real-time microphone capture.

    .\.venv\Scripts\python.exe -m pytest -q
    .\.venv\Scripts\python.exe scripts/smoke_desktop.py
    .\.venv\Scripts\python.exe -m scripts.benchmark_voice
    .\.venv\Scripts\python.exe -m scripts.benchmark_routes --live --overdrive --calculator
    .\.venv\Scripts\python.exe main.py --desktop

Reports are local in data/route-report.json, data/route-*.json and data/voice-report.json.
