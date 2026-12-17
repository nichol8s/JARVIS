# Changelog

## Unreleased (`feature/gemini-development`)

### Fixed
- **State machine lock on follow-up queries (`core/events.py`)**: Permitted `SPEAKING -> THINKING/EXECUTING` and `EXECUTING -> THINKING` transitions so submitting a second question while speech plays no longer gets silently dropped.
- **White scrollbar rectangle & compact clipping (`ui/Capsule.qml`, `ui/desktop.py`)**: Replaced default system `ScrollBar` with a pure-QML translucent dark-glass scrollbar, removed `setMask` clipping that hid compact long-answer cards, moved compact action click-catching to an unclipped non-activating `HitZone`, aligned compact shadow scaling, and fixed `d.text()` size reset when expanded.
- **Escape & speech interruption lifecycle (`ui/desktop.py`)**: Global `Escape` collapses an expanded panel before dismissing; `Stop` pill / Escape during speaking stops TTS cleanly while keeping the written answer intact.
- **Repeated export collision (`ui/desktop.py`)**: Auto-increments export titles (`(2)`, `(3)`) and passes confirmation handler so saving/exporting multiple notes never fails with overwrite errors.
- **Search highlighting inside inline code (`ui/markdown.py`)**: Highlights matching terms inside inline code and rendered math expressions.

### Added
- **Expanded reading experience (`ui/markdown.py`, `ui/Capsule.qml`)**: Dark-glass RichText Markdown renderer with code blocks, tables, formatted formulas, clickable links, inline **Find**, **Copy code**, **Regenerate**, **Continue**, and **Follow up**.
- **Orb state feedback (`ui/Orb.qml`)**: Distinct state styling across listening, thinking, researching, executing, speaking, success, error, awaiting approval, offline, and context-ready.
- **Global Desktop Copilot & Writing Assistant (`core/copilot.py`, `tools/writing.py`, `ui/CopilotMenu.qml`, `ui/hotkey.py`)**: `Ctrl+Alt+K` contextual menu with sensitive-window exclusions, deterministic sub-millisecond English spell/grammar fixes, LRU-cached local LLM rewrites/translations (English, Hindi, Malayalam architecture), and verified safe text replacement with Undo.
- **Coding Copilot, Terminal Intelligence & VS Code Bridge (`tools/coding.py`, `core/bridge.py`, `integrations/vscode-jarvis/`)**: Static Python/JSON/security diagnostics, Python/PowerShell/Git/pip terminal error classifier, diff-previewed workspace file patcher with rollback, authenticated loopback `EditorBridge`, and minimal VS Code extension package.
- **Persistent Memory & Complete Settings (`core/memory.py`, `ui/preferences.py`)**: Privacy-filtered local SQLite memory store with search/export/clear, plus Writing & Coding, Memory, Performance, and About preferences pages.
