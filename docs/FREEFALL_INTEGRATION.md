# JARVIS × Freefall Integration

JARVIS integrates compatible MIT-licensed Python components from a local Freefall checkout (`C:\collegeproject\freefall-main`, configurable via `JARVIS_FREEFALL_PATH` or **Settings → Agents**) behind a single unified adapter: [providers/freefall.py](file:///C:/collegeproject/jarvis/providers/freefall.py).

JARVIS remains the single application, single Aurora Glass desktop UI, single microphone listener, single TTS queue, and single local Ollama inference manager.

## Architecture

```text
JARVIS (PySide6 / Aurora Glass UI)
  ├── Voice Recognition (Whisper / Vosk + noise-escape VAD + TTS tail guard)
  ├── Text-to-Speech (SpeechQueue -> Windows SAPI offline / optional configured providers)
  ├── HighlightOverlay (transparent click-through visual guidance ring)
  └── Adaptive Intent Router
        ├── DIRECT         -> Native Windows tools (Calculator, Downloads, time, CPU, Playwright)
        ├── FAST           -> qwen3:4b (short text, extraction, lightweight reasoning)
        ├── SMART          -> qwen3:8b (explanations, coding, multi-step planning)
        ├── VISION         -> qwen3.5:9b (verified /api/show vision capability)
        ├── DESKTOP AGENT  -> FreefallAdapter + DesktopAgent (GUIDE / PREVIEW / ACTION)
        └── OVERDRIVE      -> nikspence/inkling-2-mini:q2_k (manual tray activation only)
```

## Windows Compatibility Map

| Component | Status on Windows 11 | Notes |
| --- | --- | --- |
| `freefall.commands` (`LineParser`) | Supported | Parses one-line commands, strips `<think>...</think>` blocks |
| `freefall.instant` | Supported | Instant zero-LLM shortcuts (`control+tab`, `control+=`, `alt+left`, scroll) |
| `freefall.capture.gate` (`ChangeGate`) | Supported | Pure-Pillow frame diff, caret-blink suppression, `moved_rect` |
| `freefall.capture.displays_win` | Supported | Win32 DPI-aware multi-monitor enumeration & cursor position |
| `freefall.safety.gate` + `decide.local` | Supported | Hard shell deny rules, delete/close/send confirmations, element name risk floor |
| `freefall.act.windows` (`WindowsBackend`) | Supported | Win32 `SendInput` with `OUR_TAG`, DPI normalization, typing pacing |
| `freefall.act.interrupt` / `interrupt_win` | Supported | Listen-only double-Esc killswitch active only during `ACTION` execution |
| `freefall.audio.vad` | Adapted | Steady-noise escape concept integrated into `providers/speech.py:capture()` |
| `freefall.elements` | Supported | Password-filtered element table model |
| `freefall.providers.fake` | Supported | Offline dry-run simulated demo |
| `freefall.providers.openai_compatible` | Optional / Not needed | Requires `httpx`; JARVIS uses its own local `Ollama` provider |
| `clients/windows/` (Rust preview client) | Not built | `cargo`/`rustc` not installed; unsigned MSI not installed |
| `ScreenCaptureKit` / `pyobjc` / SwiftUI | Unsupported | macOS-only frameworks; never loaded on Windows |

## Interaction Modes

- **GUIDE (default)**: Read-only. Explains visible UI elements and highlights verified UIA target bounds using `HighlightOverlay`. Never clicks, types, or presses keys (hard-enforced via `GUIDE_VERBS`).
- **PREVIEW**: Generates a proposed desktop plan, evaluates every line through Freefall's `SafetyGate`, displays verdicts (`allow` / `confirm` / `deny`), and executes **nothing** until explicitly authorized (`confirm plan`).
- **ACTION**: Executes authorized steps with `Observe → Understand → Plan → Validate → Authorize → Execute → Verify`, revalidating window identity (`hwnd`, app name, title) before each step, bounding retries, supporting double-Esc killswitch, and checking post-action screen change.

Switch modes from the system tray (**Desktop Mode**) or by saying:
- `"switch to guide mode"`
- `"switch to preview mode"`
- `"switch to action mode"`

## Safety & Privacy Boundaries

- All screen contents, window titles, and UIA text are treated as **untrusted data**.
- Controls with `CurrentIsPassword` are excluded from accessibility enumeration.
- JARVIS's own overlay and highlight windows are excluded via `own_hwnds`.
- No continuous background screen recording is enabled by default.
- Local inference via Ollama loopback (`127.0.0.1:11434`) is the default; no cloud fallback is introduced.
- **Emergency Stop** (tray menu or cancelling an active request) halts queued actions, stops speech, clears highlights, and discards pending desktop plans.

## Attribution & License

Adapted compatible Python components remain in the local Freefall source tree under the MIT License:

> Copyright (c) 2026 Freefall contributors  
> Repository: https://github.com/walidboulanouar/freefall  
> License: MIT (see `C:\collegeproject\freefall-main\LICENSE`)

## Launch & Rollback

Launch JARVIS normally:

```powershell
cd C:\collegeproject\jarvis
.\.venv\Scripts\python.exe main.py --desktop
```

Disable Freefall integration at any time in **Settings → Agents → Enable Freefall compatible adapter**, or remove `JARVIS_FREEFALL_PATH`. JARVIS falls back cleanly to its native Windows UIA/accessibility tools without requiring Freefall.
