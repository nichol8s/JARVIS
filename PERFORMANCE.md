# Performance & Hardware Optimization

## Target Hardware Profile

- Windows 11 laptop
- Intel Core i5
- 16 GB System RAM
- NVIDIA RTX 3050 (4 GB VRAM)

## Optimization Architecture

1. **Deterministic First**: Common time, CPU/RAM metrics, volume, window actions, calculator arithmetic, folder opening, app launching, and YouTube compound searches resolve in Python without waking any LLM.
2. **Sub-millisecond Local Writing Checks**: `tools/writing.py:local_quick_fix()` handles common English capitalization, typos, and punctuation deterministically before/without invoking Ollama. Results from both local and Ollama suggestions are cached in an LRU cache.
3. **RAM-Aware Model Routing (`providers/models.py`)**: Reads benchmark measurements (`data/model-benchmark.json`) and live `psutil.virtual_memory().available`. Keeps `qwen3:4b` as low-latency default and unloads non-vision models before loading vision models when free RAM is tight. `gpt-oss:20b` is excluded from automatic routing on 16 GB hardware.
4. **CPU Whisper + Scene-Graph GPU QML**: `faster-whisper` runs CPU INT8 on demand (`compute_type="int8"`) to leave RTX 3050 VRAM free for Ollama, while Qt Quick animates Canvas gradients and transforms on the GPU with animations halted when dormant.

## Observed Live Measurements (This Machine)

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
