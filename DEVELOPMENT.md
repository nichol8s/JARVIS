# Development Guide

## Environment Requirements

- Windows 11
- Python 3.12 (`.venv`)
- Ollama running locally on `http://127.0.0.1:11434`
- Chromium browser (Brave, Edge, or Chrome) for browser automation

## Repository Layout

- `config/` — `.env` / `Settings` configuration (`config/settings.py`)
- `core/` — Assistant, Agent, Events state machine, Router, Skills, Override, Memory, Copilot, EditorBridge
- `providers/` — Base provider protocol, Ollama loopback client, Model router & vision selection, Speech STT, TTS providers
- `tools/` — Approved app discovery (`local.py`), FileSystemController (`filesystem.py`), ArtifactEngine (`artifacts.py`), WritingAssistant (`writing.py`), CodingCopilot (`coding.py`), ScreenContextManager (`screen.py`), Window & Computer actions (`windows_actions.py`, `computer.py`), Documents, Browser, Mail, Registry
- `ui/` — Desktop orchestrator, QML views (`Capsule.qml`, `Aurora.qml`, `Edges.qml`, `Orb.qml`, `CopilotMenu.qml`), Dark RichText converter (`markdown.py`), Preferences dialog, Hotkeys, Voice capture, Doctor checks
- `integrations/vscode-jarvis/` — Optional VS Code extension client for local `EditorBridge`
- `tests/` — Automated pytest suite

## Running Checks

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe scripts/doctor.py
```

Live desktop UI/focus/browser checks require an active Windows desktop session:

```powershell
.\.venv\Scripts\python.exe scripts/check_focus.py
.\.venv\Scripts\python.exe scripts/check_aurora.py
.\.venv\Scripts\python.exe scripts/check_context.py
```

## Runtime Files (Ignored by Git)

Fresh installations create these local paths automatically under `data/`:

- `data/settings/desktop.json`
- `data/logs/jarvis.log`
- `data/tasks.sqlite3`
- `data/memory.sqlite3`
- `data/runtime/bridge.json` (created when bridge starts; removed on shutdown)
