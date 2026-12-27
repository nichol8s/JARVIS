# JARVIS × Freefall — Full System Audit

Audit completed after recovering the interrupted Codex working tree on **2026-12-27** (`Windows 11`, `Intel Core i5`, `16 GB RAM`, `NVIDIA RTX 3050 4 GB VRAM`, `Python 3.12.10`, Ollama `127.0.0.1:11434`).

## Issues Found & Repaired During Handover

1. **Startup blocked native commands (`ui/desktop.py`)**: `apply_backend()` called `desktop_agent.set_mode(default_interaction_mode)` on startup, setting `apply_native_mode = True` and causing `"Open Calculator"`, `"Calculate 17 multiplied by 23"`, and `"Clear Calculator"` to be blocked by Guide mode out of the box. Fixed by setting `desktop_agent.mode` directly on initial boot without forcing `apply_native_mode = True` until the user explicitly switches modes.
2. **Misplaced Qt `@Slot` decorator (`ui/desktop.py`)**: `@Slot(object, str, str)` sat on `review_desktop_plan(self, plan)` instead of `_apply_highlight(self, bounds, label, mode)`, risking queued signal mismatch on highlight updates. Fixed.
3. **Preview confirm dialog focus race (`ui/desktop.py`, `core/agent.py`)**: Added an 80 ms settle wait after `restore_focus()` when confirming from the Preview dialog, and allowed `confirm plan <ticket>` submitted through JARVIS's own capsule when `screen.target == pending.hwnd`.
4. **Freefall `text` vs `unicode` event bug (`providers/freefall.py`)**: Confirmed `providers/freefall.py` sends `OSEvent("unicode", text=ch)` and added a regression test proving Freefall's `WindowsBackend.post(OSEvent("text", ...))` raises `ValueError("unknown event kind text")`.
5. **Scroll verification false failures (`core/desktop_agent.py`)**: When a browser's UIA `Document` omits `ScrollPattern`, `execute_pending()` now falls back to `ChangeGate` visual change verification instead of unconditionally reporting `ok=False`.
6. **Tool results missing from conversation history (`core/assistant.py`)**: `Agent.execute()` results (e.g., `"Calculator shows 391."`) were saved to `last_answer` but never appended to `self.history`, breaking follow-ups like `"What was the result?"`. Fixed and verified live (`"The result of multiplying 17 by 23 is 391."`).
7. **Expired plan ordering (`core/desktop_agent.py`)**: Checked plan expiration (120 s) before Win32 window handle verification so expired plans reliably report `expired`.
8. **Calculator skill scope & focus settle (`core/skills.py`, `tools/calculator.py`)**: Narrowed `calculator_control` regex so generic commands like `"open the settings menu"` are never hijacked; added `"clear calculator"` and brief UWP focus-settle waits.
9. **Active-window capture fallback & phrases (`tools/screen.py`)**: Added `capture_region` fallback if `ImageGrab.grab(window=hwnd)` raises `OSError`/`ValueError`; added `"which application is currently active"` and `"what app is active"`.
10. **Ollama HTTP 500 OOM diagnostics (`providers/ollama.py`)**: Detects `std::bad_alloc` / `out of memory` / `cuda` in HTTP 500 bodies and returns an actionable memory message.
11. **Whisper low-RAM fallback (`ui/voice.py`)**: Falls back gracefully to `Vosk` when `check_headroom()` raises `ProviderError` instead of aborting the voice turn.

## Final Optimization Pass Additions

- **STT & TTS optimization** ([VOICE_PERFORMANCE.md](VOICE_PERFORMANCE.md)): Removed Whisper `initial_prompt` (boosting `base.en` to **8/8 exact, 0/8 false reviews, 424.2 ms median, +145 MiB RSS** — 3× faster than `small.en`), added `release_speech_caches()`, spoken-number normalization for Vosk fallback, duplicate transcript suppression (`1.2 s`), and `"stop talking"` / `"stop speaking"` interruption grammar.
- **Natural conversational commands**: Added `"Now multiply 17 by 23"`, `"Open my Downloads instead"`, `"Actually, forget that"`, and immediate `"Stop talking"` handling without invoking an LLM.
- **Vision & RAM scheduling**: Switched `models.py:describe()` to `960×640 JPEG q=82` (**54% fewer vision tokens**, cold total **`23.2 s`** including `qwen3:4b` unload, down from **`41.4 s`**) and added `engine.release_previous()` + `release_speech_caches()` before vision RAM floor checks so text→vision switching succeeds reliably on 16 GB RAM.
- **Extended reliability**: **`55 / 55`** mixed commands passed (`RSS 55→98 MiB`, `threads 1→1`, native median `11.38 ms`, clean `ollama ps`). **`231 / 231`** pytest tests passing.

## Real Computer-Use Agent & AI Cursor Repairs

See [USER_ACCEPTANCE_TESTS.md](USER_ACCEPTANCE_TESTS.md) and [AI_CURSOR_ARCHITECTURE.md](AI_CURSOR_ARCHITECTURE.md) for full root-cause analysis and real screenshots in `data/evidence/`.

- Fixed all 7 personal acceptance failures: Guide Mode auto-resolves Calculator/browser controls (`404 ms`), empty/malformed planner returns actionable errors, Windows 11 tabbed Notepad `find_notepad_editor()` retries safely, natural math/guide paraphrases route deterministically, `TaskContext` grounds `"What was the result?"` (`57.5 ms`, zero LLM), `DEFAULT_PROMPT` is concise, and Aurora Glass opacity raised (`Liquid 0.90 < Aurora 0.94 < Smoked 0.96`).
- Implemented independent transparent click-through `AICursorOverlay` (`tools/ai_cursor.py`) with dark obsidian label pill, halo, trail, scan arc, click pulse, DPI/multi-monitor mapping, and automatic focus/move invalidation.
- Switched saved `data/settings/desktop.json` `quality` to **`base.en`** (backup at `data/settings/desktop.json.bak`).

## Functional Verification Matrix

| Subsystem | Status | Evidence |
| --- | :---: | --- |
| Automated regression suite | **Pass** | `228 passed in 9.99s` (up from 219) |
| Aurora Glass desktop boot & shutdown | **Pass** | Live boot `156.56 ms` (warm) / `563.97 ms` (first post-fix); clean `shutdown()` |
| Freefall direct Python adapter | **Pass** | v0.3.1, 17 compatible modules loaded, `unicode` event verified |
| Guide Mode + Highlight overlay | **Pass** | Live Calculator Equals found & highlighted (`HIGHLIGHT_VISIBLE=True`, `582.79 ms`) |
| Preview Mode (no early typing) | **Pass** | Live Notepad text empty before Confirm (`279.86 ms`) |
| Execute Mode (verified typing) | **Pass** | Live Notepad verified `'JARVIS desktop integration test completed.'`; refuses non-empty |
| Wrong-window protection | **Pass** | Live check aborted mismatched app (`ApplicationFrameHost -> Notepad`), Notepad len `0` |
| Confirmation ticket & expiry | **Pass** | Automated tests reject wrong ticket & >120 s expired plan |
| Calculator control | **Pass** | Live open (`902 ms`), `17 × 23 = 391` (`659 ms`), Clear (`1,098 ms`) |
| File Explorer | **Pass** | Live `Open Downloads.` (`145.94 ms`) |
| Browser control (controlled page) | **Pass** | Installed Chromium browser via Playwright (`1,092 ms`): title, `scrollY 0→600→0`, error text |
| Conversation follow-up context | **Pass** | Live `"What was the result?"` returned `'The result of multiplying 17 by 23 is 391.'` |
| Ollama local inference & vision | **Pass** | Text (`qwen3:4b`/`8b`) verified; `qwen3.5:9b` live vision verified (`29.9–41.4 s` cold) |
| PDF artifact generation | **Pass** | Live `Jarvis Notes b3370021c5.pdf` (`1` page, `437` chars, contains `"attention"`) |
| Cancellation | **Pass** | Live LLM `emergency_stop()` cancelled in `~339 ms` (`939 ms` incl. `600 ms` pre-cancel wait) |
| Microphone (live human speech) | **Not Tested** | Synthetic SAPI benchmark only; physical mic test requires user |
| Speech output (acoustic speaker) | **Not Tested** | Software TTS callbacks verified; acoustic check requires user |

## Launch Command

```powershell
cd C:\collegeproject\jarvis
.\.venv\Scripts\python.exe main.py --desktop
```

See [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md) and [FREEFALL_BENCHMARKS.md](FREEFALL_BENCHMARKS.md) for detailed constraints and raw measurements.
