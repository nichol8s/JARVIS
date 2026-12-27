# JARVIS Architecture

See [runtime flow and safety](docs/ARCHITECTURE.md) for the current latency pass.

## System Overview

```mermaid
flowchart TD
    User["User (Voice / Hotkey / Copilot / VS Code)"] --> Entry["Desktop UI (ui/desktop.py) or CLI (main.py)"]
    Entry --> Router["Deterministic Router & Skills (core/router.py, core/skills.py)"]
    Router -->|Obvious command| Registry["Typed Tool Registry (tools/registry.py)"]
    Router -->|Multi-step or conversation| Assistant["Assistant & Planner (core/assistant.py, core/agent.py)"]
    Assistant --> Models["Model Router (providers/models.py) -> Ollama Loopback"]
    Assistant --> Memory["Local Memory (core/memory.py)"]
    Assistant --> Registry
    Registry --> Policy["Permission Engine & Confirmation (core/agent.py)"]
    Policy --> Tools["Validated Tools: Filesystem, Artifacts, Screen, Browser, Writing, Coding, Windows"]
    User -->|Ctrl+Alt+K| Copilot["Desktop Copilot (core/copilot.py, ui/CopilotMenu.qml)"]
    Copilot --> Writing["WritingAssistant (tools/writing.py)"]
    Copilot --> Coding["CodingCopilot (tools/coding.py)"]
    VSCode["VS Code Extension (integrations/vscode-jarvis/)"] -->|127.0.0.1 Bearer Token| Bridge["EditorBridge (core/bridge.py)"]
    Bridge --> Writing
    Bridge --> Coding
```

## Frontend Window Architecture (`ui/`)

1. **`Edges.qml` (`self.edge`)**: Fullscreen non-activating click-through ambient aurora (`Qt.WindowTransparentForInput | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE`).
2. **`Capsule.qml` (`self.cap`)**: Unmasked transparent layered surface rendering Aurora Glass (`Aurora.qml`), Companion Core, compact preview, expandable RichText Markdown panel (`ui/markdown.py`), and explicit interactive input (`Ctrl+Alt+Space`).
3. **`HitZone` (`ui/desktop.py`)**: Invisible non-activating click catcher sized exclusively over compact pill buttons (`More ↓`, `Copy`, `Stop`) so the surrounding capsule and glow never steal clicks.
4. **`Orb.qml` (`self.orb`)**: Optional draggable floating indicator synced across states (`dormant`, `listening`, `thinking`, `researching`, `executing`, `speaking`, `success`, `error`, `awaiting`).
5. **`CopilotMenu.qml` (`self.copilot_view`)**: Caret/cursor-positioned contextual menu and diff-preview card for opt-in Writing and Coding assistance.

## Backend & Tools Layer

- **Structured Tool Validation (`tools/registry.py`)**: Model-generated plans are constrained to JSON arrays of registered tool names and schemas, rejecting unknown tools, extra arguments, out-of-range values, and missing required parameters.
- **Model Selection (`providers/models.py`)**: Auto resolves short standalone language tasks to the fast model and ordinary work to the normal model. Deterministic plans remain in the existing parser and registry. Profiles include `Auto`, `Fast`, `Balanced`, `Deep`/`Powerful`, `Maximum`, `Offline`, and `Custom` modes. Explicit profiles can consult benchmark rankings. See PERFORMANCE.md for switching, voice, and request metrics.
- **Artifacts (`tools/artifacts.py`)**: Creates and re-reads/verifies `pdf`, `docx`, `xlsx`, `pptx`, `csv`, `md`, `txt`.
