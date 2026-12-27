# Changelog

## Unreleased — Real-Time Intelligence & Reliable Visual Computer Use

### Fixed
- **Natural-language compound routing (`core/assistant.py`, `core/skills.py`, `core/agent.py`, `tools/registry.py`)**: Stopped single-target allowlist rejection (`"That isn't an approved app or site."`) from firing on compound commands like `"Jarvis, open Downloads, find the latest PDF and open it."`. Added `bool` validation to `Tool.validate()`, wake-word handling in multi-step fallback, spoken-number normalization, and preserved shell/URI/`SHELL_BLOCKLIST` denials.
- **Calculator zombie-frame handling (`tools/calculator.py`)**: Filtered out empty 7-descendant `ApplicationFrameHost` Calculator stubs so JARVIS always selects or launches a hydrated Standard Calculator window (`17 × 23 = 391`, 7/7 buttons `before_act=True`).
- **Paint control truncation & observe loops (`core/autonomous_loop.py`, `tools/local.py`)**: Prioritized goal-matching UIA controls in planner observations (`max_controls=90`), added safe `mspaint.exe` launch resolution, stripped echoed role prefixes (`ListItem: System`), raised semantic fuzzy matching threshold to `0.82` (blocking `Shapes → Share`), and added idempotent loop termination.
- **Cross-app Notepad task memory (`core/desktop_agent.py`, `core/skills.py`)**: Extended `TaskContext` with verified result/file/objective tracking (600 s expiry) and wired `"write the result in Notepad"` to write only verified prior results with visual AI cursor sync and readback verification.
- **Screen awareness (`tools/screen.py`)**: Added routing for `"Check my screen and see what am I doing."`, `"What am I doing right now?"`, `"What changed?"`, and `"Read this paragraph."`, with Layer 2 WinRT OCR fallback and grounded deterministic fallback.

### Added
- **`core/realtime.py`**: Single `RealtimeHub` providing `ConversationSession` (continuous follow-up window), `SentenceChunker` (streaming TTS splitter with `<think>`/JSON/duplicate suppression), opt-in `LiveScreenWatcher` (zero screenshots/GPU idle), opt-in cooldown-gated `ProactiveMonitor`, and `frame_digest()` deduplication.
- **`tools/visual_workflows.py`**: `find_and_open_file_visually()` with extension allowlist (`SAFE_OPEN_EXTENSIONS`), `st_mtime` sorting, bounded scrolling, real AI cursor arrival sync, UIA `Invoke` + safe viewer verification.
- **Built-in Windows 11 WinRT OCR** (`windows_ocr_lines()`): zero-install fallback (`en-GB`/`en-US`, ~`638 ms`).
- **Persisted real-time settings** in `ui/preferences.py` (`live_conversation`, `conversation_timeout_s`, `live_screen_awareness=False`, `screen_poll_ms`, `proactive_assistance=False`, `streaming_tts`).
- **Documentation**: `docs/REALTIME_ARCHITECTURE.md`, `docs/SCREEN_AWARENESS.md`, `docs/PERFORMANCE_BENCHMARKS.md`, updated `docs/UNIVERSAL_COMPUTER_USE.md` and `docs/KNOWN_LIMITATIONS.md`.
- **Tests**: `tests/test_autonomous_loop.py`, `tests/test_natural_routing.py`, `tests/test_realtime_and_fixes.py` (**`289 passed in 42.53s`**).
