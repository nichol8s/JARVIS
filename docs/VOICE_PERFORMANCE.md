# Voice & Speech Performance Optimization

Measured live on this Windows 11 laptop (`Intel Core i5`, `16 GB RAM`, `RTX 3050 4 GB VRAM`, Python `3.12.10`). All automated audio benchmarks used offline Windows SAPI in-memory PCM streams (zero room acoustics); human live-microphone testing remains a manual step below.

## Speech Recognition Benchmark (8 Identical Commands)

Commands tested:
1. `"Open Calculator"`
2. `"Open Downloads"`
3. `"Show me where the Equals button is"`
4. `"Now multiply 17 by 23"`
5. `"What was the result"`
6. `"Stop talking"`
7. `"Open my Downloads instead"`
8. `"Explain artificial intelligence in two sentences"`

| Engine & Config | Load Time | RSS RAM Delta | Exact | False Reviews | Median Latency |
| --- | ---: | ---: | :---: | :---: | ---: |
| `Vosk` (`small-en-us-0.15`) | `784.2 ms` | `+128 MiB` | `7/8` (spelled out numbers)* | `0/8` | `1,000.9 ms` |
| `Whisper base.en` (`with_prompt`) | `3,287.7 ms` | `+145 MiB` | `8/8` | `1/8` (`Stop talking` `0.527`) | `445.2 ms` |
| **`Whisper base.en` (`no_prompt`)** | **`3,287.7 ms`** | **`+145 MiB`** | **`8/8`** | **`0/8`** | **`424.2 ms`** |
| `Whisper small.en` (`with_prompt`) | `1,910.2 ms` | `+188 MiB` | `8/8` | `2/8` | `1,293.2 ms` |
| `Whisper small.en` (`no_prompt`) | `1,910.2 ms` | `+188 MiB` | `8/8` | `3/8` | `1,257.3 ms` |

*\*Added `_replace_spoken_numbers()` in `providers/speech.py` after this benchmark so Vosk fallback math commands convert `"seventeen by twenty three"` → `"17 by 23"`.*

### Key Finding & Default Selection

- **`Whisper base.en` with `initial_prompt=None`** is the best measured default: **8/8 exact**, **0/8 false reviews**, **3.0× faster** median latency than `small.en` (`424 ms` vs `1,293 ms`), and **43 MiB leaner** RSS memory.
- Removing `initial_prompt` also eliminated the `"Stop talking"` false review on `base.en`.
- `data/settings/desktop.json` currently stores `"quality": "small.en"`. Switch **Settings → Voice → Whisper quality** to **`base.en`** to match the optimal measured default.

## Offline Windows SAPI TTS Benchmark

Test phrase: `"Calculator shows 391. The Equals button is highlighted on your screen."` (in-memory `SpMemoryStream`).

| Installed Voice | Synthesis Latency | PCM Output Size | Notes |
| --- | ---: | ---: | --- |
| `Microsoft David Desktop - English (United States)` | `37.84 ms` | `303,562 B` | Fastest offline voice |
| `Microsoft Zira Desktop - English (United States)` | `65.71 ms` | `293,630 B` | Clear neutral US voice |
| `Microsoft Hazel Desktop - English (Great Britain)` | `76.36 ms` | `348,932 B` | Current saved voice; closer to Indian English cadence |

All voices run offline on CPU with zero VRAM usage, ordered sentence-level streaming (`SpeechQueue`), single playback lock (zero overlapping audio), and `wait_for_playback_tail()` anti-feedback guard so JARVIS does not transcribe its own spoken tail.

## Voice & Resource Optimizations Implemented

- **Duration-weighted confidence** (`Whisper.score_segments()`): prevents short trailing silence segments from forcing false Confirm/Retry prompts.
- **Steady-noise escape VAD** (`providers/speech.py:capture()`): adapted from Freefall's `EnergyVAD` so laptop fan hum ends cleanly instead of marking recordings `clipped=True`.
- **Duplicate suppression** (`ui/voice.py:_is_duplicate_transcript()`): suppresses identical transcripts emitted within `1.2 s`.
- **TTS interruption grammar** (`ui/voice.py:listen_for_stop()`): recognizes `"jarvis stop"`, `"jarvis cancel"`, `"stop talking"`, and `"stop speaking"`.
- **Shared RAM release** (`providers/speech.py:release_speech_caches()`): automatically called by `lifecycle.py` and `models.py:describe()` under tight RAM before loading vision/large models so Whisper + `qwen3.5:9b` do not exhaust 16 GB RAM.
- **Editable review UI** (`ui/Capsule.qml`): displays the recognized transcript visibly with **Confirm / Edit / Retry / Cancel** buttons.

## Interactive Human Voice Verification Checklist

Run `.\.venv\Scripts\python.exe main.py --desktop`, set **Settings → Voice → Whisper quality = `base.en`**, unmute voice, and test aloud in your normal Indian English accent:

1. Press `Ctrl+Space` → say **"Jarvis, open Calculator."** → verifies immediate dispatch without Confirm/Retry.
2. Press `Ctrl+Space` → say **"Show me where the Equals button is."** → verifies highlight ring over Equals.
3. Press `Ctrl+Space` → say **"Now multiply 17 by 23."** → verifies `Calculator shows 391.`
4. Press `Ctrl+Space` → say **"What was the result?"** → verifies follow-up recall of `391`.
5. Press `Ctrl+Space` → say **"Explain artificial intelligence in detail."** → while speaking, say **"Stop talking."** (or press `Esc`) → verifies immediate speech stop without self-triggering.
6. Press `Ctrl+Space` → say **"Actually, forget that."** → verifies clean reset.
7. Press `Ctrl+Space` → say **"Open my Downloads instead."** → verifies Explorer opens `Downloads`.
8. Check that a noisy fan or pause does **not** falsely force Confirm/Retry, and that ambiguous/destructive phrases (e.g. `"delete ..."`) still trigger review cleanly.
