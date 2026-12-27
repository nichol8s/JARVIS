# JARVIS × Freefall Benchmarks

All measurements were recorded live on this Windows 11 laptop (`Intel Core i5`, `16,068 MiB RAM`, `NVIDIA RTX 3050 4 GB VRAM`, Python `3.12.10`, Ollama local loopback `127.0.0.1:11434`). No synthetic values are substituted for unavailable metrics.

## Verified Ollama Model Capabilities (`/api/show`)

| Model | Size | Completion | Tools | Thinking | Vision | Routing Role |
| --- | ---: | :---: | :---: | :---: | :---: | --- |
| `qwen3:4b` | 2.5 GB | Yes | Yes | Yes | **No** | `FAST` |
| `qwen3:8b` | 5.2 GB | Yes | Yes | Yes | **No** | `SMART` |
| `qwen3.5:9b` | 6.6 GB | Yes | Yes | Yes | **Yes** | `VISION` |
| `gemma3:12b` | 8.2 GB | Yes | No | No | Yes | Not auto-routed (size) |
| `gpt-oss:20b` | 13 GB | Yes | Yes | Yes | No | Not auto-routed (size) |
| `nikspence/inkling-2-mini:q2_k` | 11 GB | Yes | Yes | No | Yes | `OVERDRIVE` (manual only) |

## Direct, Adapter & Screen Perception Latency

| Operation | Latency | Notes |
| --- | ---: | --- |
| `what time is it` | `7.98 ms` | Baseline: `12.24 ms` (zero LLM calls) |
| `what is my cpu usage` | `207.61 ms` | Baseline: `224.99 ms` (includes `psutil.cpu_percent(0.2)`) |
| `freefall status` (cold adapter import) | `214.42 ms` | Loads 16 compatible `freefall` v0.3.1 modules |
| `freefall.available()` (warm) | `0.10 ms` | Cached in process |
| `switch to guide mode` | `0.19 ms` | Deterministic mode switch |
| `screen_plan("explain this error")` | `0.01 ms` | Deterministic intent match |
| `freefall.match_instant("next tab")` | `0.43 ms` | Returns `['press control+tab']` |
| `ChangeGate` first frame (1280×720) | `5.63 ms` | `(True, True, 255.0)` |
| `ChangeGate` identical frame (1280×720) | `1.35 ms` | `(False, False, 0.0)` — skips vision inference |

## Live Vision Verification (`qwen3.5:9b`, cold load)

Test input: 640×360 synthetic UI image showing `"Error 404: Configuration file missing"` and a blue `"Save Settings"` button.

- **First run (concurrent with `benchmark_voice`)**: Failed with Ollama `HTTP 500` (`mtmd_init_from_file: std::bad_alloc`) because simultaneous Whisper + `qwen3.5:9b` drove free host RAM down to `507 MiB`.
- **Isolated run (`keep_alive="0s"`)**:
  - Total cold load + image encode + generation: **`41,399.53 ms`**
  - Host available RAM: `5,398 MiB` before → `1,150 MiB` after
  - GPU VRAM: `592 MiB` used (`3,503 MiB` free) before → `3,380 MiB` used (`715 MiB` free) after, `10%` GPU util
  - Verified output: `The error shown is "Error 404: Configuration file missing" and the blue button is labeled "Save Settings".`
  - Post-run `ollama ps`: empty (clean release)

## Synthetic Voice Benchmark (`scripts.benchmark_voice`)

Offline SAPI in-memory stream (6 commands per engine, normalized before routing). Does not measure live microphone acoustics.

| Engine | Cold `stt_ready_ms` | Warm `stt_ms` range | Exact | Correct | Needs review |
| --- | ---: | --- | :---: | :---: | :---: |
| `Vosk` | `690.11 ms` | `14.8–55.7 ms` (finalize only) | 6/6 | 6/6 | **0/6** |
| `Whisper base.en` | `2,059.6 ms` | `566.5–696.6 ms` | 6/6 | 6/6 | **0/6** |
| `Whisper small.en` | `2,615.4 ms` | `1,312.1–1,403.4 ms` | 6/6 | 6/6 | **2/6** (down from 3/6) |

`data/settings/desktop.json` currently has `quality: "small.en"`, which produced confidence `0.4586` on `"open calculator"` (triggering review) while `base.en` achieved `0.6132` with 0/6 false reviews and >2× faster warm transcription. Real-microphone Indian English testing remains a manual user step.

## Automated Verification Summary

- `pytest`: **231 passed in 10.04s** (203 initial → 219 after Freefall → 228 after handover → 231 after final optimization)
- `scripts/smoke_desktop.py`: Passed (`Edge WS_EX_TRANSPARENT: True`, live CPU dispatch, clean `deactivating -> dormant` shutdown)

## Final Optimization Pass Benchmarks

See [VOICE_PERFORMANCE.md](VOICE_PERFORMANCE.md) for full 8-command STT and SAPI TTS tables.

### Vision Preprocessing & Residency (`qwen3.5:9b`, 1440×900 test UI image)

| Config | Image Size | `prompt_tokens` | Load ms | Prompt Eval ms | Total ms | RAM Avail MiB |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `1440×1000 PNG ctx=4096` (cold) | `9.9 KB` | `1,285` | `16,796` | `4,928` | `26,235` | `1,080` |
| `1440×1000 PNG ctx=4096` (warm) | `9.9 KB` | `1,285` | `17.3` | `251.2` | `5,105` | `1,086` |
| `960×640 JPEG q=82 ctx=2048` (reload) | `11.4 KB` | **`595`** (−54%) | `19,266` | `3,467` | `27,386` | `1,213` |
| `800×600 JPEG q=82 ctx=2048` (warm) | `9.2 KB` | **`425`** (−67%) | `15.8` | `2,266` | `7,160` | `1,078` |
| **Final `960×640 JPEG ctx=4096` (incl. `qwen3:4b` unload)** | — | — | cold | — | **`23,234`** (was `41,400`) | `1,073` (`2,077` VRAM free) |

### 55-Command Extended Reliability & Stability Test

- **Result**: **`55 / 55 passed (0 failed)`**, 0 crashes, 0 deadlocks
- **Process RSS**: `55 MiB → 98 MiB` (`+43 MiB` total delta)
- **Active threads**: `1 → 1` (zero thread leaks)
- **Native deterministic median**: **`11.38 ms`**
- **Warm `qwen3:4b` text**: `fast_1` **`871.26 ms`**, `followup_391` **`1,899.15 ms`**
- **Post-run `ollama ps`**: empty (clean unload)

## Live Windows Desktop Audit Measurements (Post-Handover Repairs)

| Operation | Latency | Result |
| --- | ---: | --- |
| Desktop boot (warm / cold) | `156.56 ms` / `563.97 ms` | Aurora Glass + tray + bridge |
| `Hello, JARVIS.` | `454.15 ms` | `'Hello. How can I help?'` |
| `Open Calculator.` | `902.07 ms` | `'Calculator window verified.'` |
| `Which application is currently active?` | `54.71 ms` | `'ApplicationFrameHost · Calculator'` |
| `Show me where the Equals button is.` | **`582.79 ms`** | `HIGHLIGHT_VISIBLE=True` at `(1364, 846, 1460, 910)` (was `~73.8 s` historical cold guide) |
| `Calculate 17 multiplied by 23 using Calculator.` | `658.79 ms` | `'Calculator shows 391.'` |
| `Clear Calculator.` | `1,097.62 ms` | `"Invoked Clear. Calculator's display or navigation items changed."` |
| `Open Downloads.` | `145.94 ms` | `'Opened C:\\Users\\nikhi\\Downloads.'` |
| `Switch to Preview Mode.` | `59.05 ms` | `'Switched desktop interaction mode to PREVIEW.'` |
| `Type "JARVIS desktop integration test completed."` (Preview) | `279.86 ms` | Notepad stayed empty (`''`) |
| `confirm plan <ticket>` (wrong app guard) | Instant | Aborted: `'Active app changed (ApplicationFrameHost -> Notepad)...'`, len `0` |
| `cancel plan` | `53.73 ms` | `'Pending desktop plan cancelled.'` |
| `Freefall status` | `67.87 ms` | v0.3.1, 17 compatible modules loaded |
| `Explain self-attention in one sentence.` | `3,176.59 ms` | Accurate 1-sentence answer |
| Transformers + PDF export | `22,343.55 ms` | Real PDF created (`1` page, `437` chars, verified via `pypdf`) |
| Live LLM cancellation (`emergency_stop`) | `~339 ms` after trigger | `938.88 ms` total including `600 ms` pre-cancel run |
| Controlled browser page (Playwright, installed browser) | `1,092.18 ms` | Title verified, `scrollY 0→600→0`, test error read |
| Follow-up `"What was the result?"` (cold `qwen3:4b`) | `14,463.88 ms` | `'The result of multiplying 17 by 23 is 391.'` |
| Live `qwen3.5:9b` vision (cold, from `jarvis.log`) | `29,898.62 ms` | `model_load_ms=21,054.34`, `first_token_ms=24,352.76`, `6.13 tok/s`, VRAM `3,418 MiB` |
