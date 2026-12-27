# Known Limitations & Hardware Constraints

This document reflects verified limitations observed on the target laptop (`Windows 11`, `Intel Core i5`, `16 GB RAM`, `NVIDIA RTX 3050 4 GB VRAM`, `Python 3.12.10`).

## Hardware & Local Model Constraints

- **RAM pressure with vision or large models**: Running `qwen3.5:9b` vision concurrently with Whisper (`small.en` / `base.en`) exhausted 16 GB RAM down to ~507 MiB available and triggered Ollama `HTTP 500` (`mtmd_init_from_file: std::bad_alloc`). JARVIS mitigates this via `lifecycle.lock` serialization across Ollama and Whisper, `keep_alive="0s"` on low RAM, and actionable OOM errors in `providers/ollama.py`.
- **Vision latency**: Cold multimodal load + inference on `qwen3.5:9b` (with `960×640 JPEG q=82`, 54% fewer image tokens) measured **`23.2 s`** including unloading `qwen3:4b` (down from **`41.4 s`** isolated baseline); warm `qwen3.5:9b` vision runs in **`~5.1–7.2 s`**. Accessibility/UIA inspection is used first whenever available (`~50–600 ms`).
- **Text-only models cannot process images**: Verified via Ollama `/api/show`: `qwen3:4b`, `qwen3:8b`, and `gpt-oss:20b` do **not** support vision. Only `qwen3.5:9b` is auto-routed for vision (`gemma3:12b` and `gpt-oss:20b` are excluded from auto-routing for size; `nikspence/inkling-2-mini:q2_k` is manual `OVERDRIVE` only).

## Freefall Windows Preview Limitations

- **Rust Windows client not built**: `C:\collegeproject\freefall-main\clients\windows\` requires `cargo`/`rustc`, which is not installed. The unsigned MSI was not installed.
- **`httpx` optional dependency not installed**: Freefall's `providers/openai_compatible.py` and `audio/stt.py` require `httpx`, which is intentionally omitted from JARVIS's `.venv` because JARVIS uses its own local `Ollama` provider and Whisper/Vosk voice stack.
- **macOS-only features unsupported**: `ScreenCaptureKit`, `pyobjc` Cocoa/Quartz/ApplicationServices, SwiftUI menu-bar app/overlay, and `AVFoundation` are never loaded on Windows.
- **Browser scroll verification**: Some Chromium/Electron views do not expose UIA `ScrollPattern` on their `Document` element; JARVIS falls back to `ChangeGate` visual change verification when `browser_scroll_position()` returns `None`.
- **Narrow typing safety**: Direct `type "..."` desktop execution targets empty Notepad editors only (`insert_empty_note`) and refuses to overwrite existing user documents.

## Voice & Audio (Manual Testing Required)

- **Live microphone acoustics**: Automated and synthetic benchmarks use offline SAPI memory streams and cannot verify room acoustics, headset behavior, Windows microphone privacy settings, or real Indian English speech accuracy.
- **Whisper `small.en` false reviews**: In synthetic benchmarks, `small.en` returned `0.4586` confidence on `"open calculator"` (triggering `2/6` review prompts, down from `3/6`), whereas `base.en` achieved `6/6` exact with `0/6` review prompts and >2× faster warm transcription (`566–697 ms`).
- **Acoustic TTS verification**: Software playback callbacks were verified, but physical speaker output and acoustic barge-in require human listening.
- **Unverified long-duration & live audio tests**: Real human microphone accuracy (Indian English / room noise), live acoustic interruption during speaker playback, and a continuous 30-minute soak stability test have not yet been executed on this machine.

## Windows Security & Focus Behavior

- **Elevated (admin) windows**: Windows UIPI blocks `SendInput` and low-level hooks from non-elevated processes targeting administrator windows.
- **Focus-stealing restrictions**: Windows may ignore programmatic `SetForegroundWindow()` calls between unrelated processes. `Preview` / `Execute` intentionally abort if the target window is no longer focused or its title/process changed.
- **Store app frames**: Windows 11 Calculator runs under `ApplicationFrameHost.exe` and is matched specifically by window title `"Calculator"` plus allowed executable names.

## Autonomous Computer-Use Generalization Limits

- **WinUI 3 navigation items**: In live generic `AutonomousAgent` testing (without the `open_settings_visually` helper), Windows 11 Settings' `System` `ListItem` did not expose UIA `InvokePattern` / `SelectionItemPattern` and `qwen3:4b` sometimes entered `observe` loops; JARVIS stops cleanly with `loop_detected` rather than faking clicks.
- **Uninstalled software**: VS Code is not installed in standard paths on this laptop, so VS Code workflows were not tested.
- **OCR fallback scope**: Built-in Windows 11 WinRT OCR (`en-GB`/`en-US`, ~`590–640 ms`) supports observation and Guide highlighting (`OCRText`), not raw unverified coordinate clicks.
