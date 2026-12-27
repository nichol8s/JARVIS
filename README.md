# JARVIS Desktop AI Companion

JARVIS is a local-first Windows 11 desktop AI assistant and context-aware companion built with Python 3.12, PySide6 / Qt Quick (`QQuickView`), Ollama local inference, faster-whisper / Vosk speech recognition, Windows UI Automation, and schema-validated computer control.

It runs cleanly on resource-constrained laptops (tested on Windows 11, Intel Core i5, 16 GB RAM, NVIDIA RTX 3050 4 GB VRAM) while preserving keyboard focus in your active workspace.

See the [local user guide](docs/USER_GUIDE.md), [performance audit](docs/PERFORMANCE_AUDIT.md), and [measured results](docs/BENCHMARK_RESULTS.md).

## Key Capabilities

- **Obsidian Aurora Glass Companion**: Minimal floating Companion Core near bottom center with subtle peripheral screen edge glow, optional floating Orb, compact contextual action bar (`Copy`, `Stop`, `More ↓`), and un-truncated expandable RichText Markdown panel (headings, lists, dark code blocks, tables, formulas, in-answer search, `Copy code`, `Read aloud`, `Export PDF/Word`, `Regenerate`, `Continue`).
- **True Non-Stealing Passive Mode**: Ambient core, visual glow, and screen edges remain click-through (`WS_EX_TRANSPARENT` + `WS_EX_NOACTIVATE`); only an explicit tiny non-activating hit zone catches clicks on compact action buttons. Explicit text entry (`Ctrl+Alt+Space`) focuses the input field cleanly and restores prior window focus afterwards.
- **Global Desktop Copilot (`Ctrl+Alt+K`)**: Opt-in context-aware floating menu near caret/pointer offering Writing Copilot fixes (`Fix grammar & spelling`, `Rewrite professionally`, `Make concise`, `Improve clarity`, `Summarize`, `Translate` across English/Hindi/Malayalam architecture) and Coding Copilot / Terminal Intelligence (`Explain`, `Find bugs & fix`, `Optimize`, `Refactor`, `Unit tests`, `Docstrings`, `Security audit`). Automatically pauses on password managers, login pages, and InPrivate/Incognito windows.
- **Screen & Context Intelligence (JARVIS × Freefall)**: On-request inspection prioritizing selected text, password-filtered UI Automation element tables, Freefall `ChangeGate` deduplication, DPI-aware multi-monitor enumeration, transparent click-through element highlighting (`HighlightOverlay`), and explicit local vision (`qwen3.5:9b`). Supports **Guide** (read-only), **Preview** (safety-checked dry run), and **Action** (verified execution with double-Esc killswitch) modes behind Aurora Glass. See [docs/FREEFALL_INTEGRATION.md](docs/FREEFALL_INTEGRATION.md).
- **Filesystem, Explorer & Artifacts**: Natural folder/file commands (`Open Downloads`, `Find my newest PDF`) backed by `FileSystemController` and Shell COM, plus verified artifact creation for `PDF`, `DOCX`, `XLSX`, `PPTX`, `MD`, `TXT`, and `CSV`.
- **Local Persistent Memory**: Searchable SQLite store (`data/memory.sqlite3`) filtering out passwords, API keys, and tokens, with export and clear controls in Preferences.
- **Voice & Override Mode**: Offline faster-whisper + Vosk wake word ("Jarvis"), Windows SAPI offline TTS with `prepare_speech()`, plus optional OpenAI & ElevenLabs streaming TTS fallback. Saying `"Jarvis override"` or `/override` triggers concise, fast crimson visual mode while preserving all security checks.
- **VS Code Authenticated Loopback Bridge**: Ephemeral loopback HTTP bridge (`127.0.0.1`) protected by a per-session bearer token (`integrations/vscode-jarvis/`).

## Quick Launch (Windows 11 PowerShell)

```powershell
.\.venv\Scripts\python.exe main.py --desktop
.\.venv\Scripts\python.exe main.py --text
.\.venv\Scripts\python.exe scripts/doctor.py
```

## Shortcuts

- `Ctrl+Space` — Activate voice companion (dismiss with `Escape` or `Ctrl+Space`; if expanded, `Escape` collapses first)
- `Ctrl+Alt+Space` — Open text input mode
- `Ctrl+Alt+K` — Open Global Desktop Copilot near selection/caret

## Setup

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
Copy-Item .env.example .env
ollama pull qwen3:8b
ollama pull qwen3.5:9b
ollama pull qwen3:4b
```

See [ARCHITECTURE.md](ARCHITECTURE.md), [DEVELOPMENT.md](DEVELOPMENT.md), [SECURITY.md](SECURITY.md), [PRIVACY.md](PRIVACY.md), [TESTING.md](TESTING.md), and [PERFORMANCE.md](PERFORMANCE.md) for details.
