# Testing Guide

## Automated Test Suite

Run the full offline unit and integration suite:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Test modules:

- `tests/test_core.py` — Router, config, Override, local app allowlist/blocklist, system metrics
- `tests/test_aurora.py` — Aurora appearance tokens, QML view compilation/transparency, screen plan routing, schema constraints
- `tests/test_upgrade.py` — Untrusted plan rejection, limits, cancellation, browser fallback
- `tests/test_native_actions.py` — Calculator, Notepad, window placement, PDF follow-up
- `tests/test_provider.py` — Ollama streaming and error handling
- `tests/test_desktop.py` — Desktop event lifecycle and tray interactions
- `tests/test_latency.py` — Latency path and deterministic fast routing
- `tests/test_jarvis4.py` — Depth prompts, full-answer preservation, vision escalation, FileSystemController CRUD, ArtifactEngine (PDF/DOCX/XLSX/PPTX/CSV), clipboard confirmation, TTS fallback
- `tests/test_response_surface.py` — QML full-response & `More ↓` survival across `speaking`/`success`
- `tests/test_preferences_commit.py` — Preferences live `Apply` stay-open, `Cancel` revert, transparent preview
- `tests/test_nextgen.py` — `Events` `SPEAKING -> THINKING` transition, all 4 QML views (`Edges`, `Capsule`, `Orb`, `CopilotMenu`), RichText HTML/search highlighting, Copilot privacy exclusions, WritingAssistant fixes & cache, CodingCopilot static checks/terminal parser/safe patch+rollback, MemoryStore secret blocking, EditorBridge Bearer auth, and operating mode aliases

## Live Windows Verification Probes

- `scripts/check_focus.py` — Verifies underlying editor retains keyboard focus & mouse clicks pass through
- `scripts/check_aurora.py` — Verifies Aurora and crimson Override transitions
- `scripts/check_context.py` — Verifies on-request screen identity and text inspection
- `scripts/smoke_desktop.py` — Verifies tray/capsule hotkey flow
