# Universal Visual Computer-Use Architecture

JARVIS now uses a single shared **Observe → Plan → Move AI Cursor → Await Arrival → Revalidate → Act → Pulse → Verify** pipeline across desktop applications.

## Core Modules

- [core/computer_use.py](file:///C:/collegeproject/jarvis/core/computer_use.py)
  - `DesktopObserver` — centralized Windows UI Automation & window snapshot observer (password-filtered).
  - `VisualCursorCoordinator` — thread-safe synchronization bridge that blocks a worker until the Qt `AICursorOverlay` emits its real arrival `Event`, recording `StepTrace(cursor_start_ts, cursor_arrived_ts, action_ts, verified_ts, ok)`.
  - `invoke_uia_control()` — generic reusable control invoker enforcing `find -> move cursor -> await arrival -> revalidate -> invoke -> pulse -> verify`.
- [tools/ai_cursor.py](file:///C:/collegeproject/jarvis/tools/ai_cursor.py)
  - Compact `190×110` click-through, non-activating `AICursorOverlay` with cubic easing, arrival event firing, action pulse, scan arc, motion trail, DPI/multi-monitor coordinate mapping, and automatic focus/move invalidation.
- [tools/visual_workflows.py](file:///C:/collegeproject/jarvis/tools/visual_workflows.py)
  - `open_folder_visually()` — opens/activates File Explorer (`CabinetWClass`), locates the sidebar folder `TreeItem`, glides AI cursor to it, invokes, and verifies title change (with honest native fallback if sidebar item unavailable).
  - `open_settings_visually()` — opens Windows Settings (`ms-settings:*`), inspects UIA, and moves cursor/highlight to target control.
  - `browser_search_visually()` — launches/activates Brave/Chrome/Edge, moves cursor to real **Address and search bar**, types query via Freefall `WindowsBackend` `unicode` events, submits Enter, and verifies title update.

## Execution Profiles (**Settings → Agents** or Tray → **Execution Profile**)

| Profile | Cursor Travel | Visual Steps | Hover Pause | Safety / Verification |
| --- | ---: | :---: | ---: | :---: |
| **Fast** | `0 ms` | Minimal | `0 ms` | Identical |
| **Visual** *(default)* | `220–320 ms` | Full step-by-step | `0 ms` | Identical |
| **Teaching** | `480–520 ms` | Full step-by-step | `180 ms` | Identical |

Tray also exposes **Pause Workflow** / **Resume**, **Desktop Mode** (`Guide` / `Preview` / `Action`), and **Emergency Stop**.

## Verified Real-Time Execution Proofs (`data/evidence/`)

- **Calculator `17 × 23 = 391`** (`calc_visual_demo.gif`, **`2,776.64 ms`**, 18 frames):
  - All 7 buttons (`Clear`, `One`, `Seven`, `Multiply by`, `Two`, `Three`, `Equals`) recorded **`before_act=True`**, `ok=True` (`281–328 ms` eased travel per step).
- **File Explorer `"Open Downloads."`** (`explorer_downloads_demo.gif`, **`5,312.64 ms`**, 36 frames):
  - Visible UIA navigation item click (`target='Downloads'`, **`before_act=True`**, `ok=True`).
- **Windows Settings `"Open display settings."`** (`settings_display_demo.gif`, **`1,348.10 ms`**, 8 frames).
- **Generic UIA Discovery**: `DesktopObserver.observe()` discovered Settings controls (`Minimize`, `Maximize`, `Close`, `Search box`, `Back`, `Home`, `System`, `Bluetooth & devices`) without a Settings-specific hardcoded button adapter.

## General-Purpose Autonomous Reasoning Loop

- [core/autonomous_loop.py](file:///C:/collegeproject/jarvis/core/autonomous_loop.py)
  - `AutonomousAgent` implements `Observe → Understand → Plan → Locate → Move AI Cursor → Await Real Arrival → Revalidate → Act → Pulse → Verify → Reobserve → Continue`.
  - Strict validated action allowlist (`observe`, `activate_window`, `open_app`, `click_control`, `highlight_control`, `type_text`, `press_shortcut`, `scroll`, `wait`, `done`) with safe-shortcut allowlist and confirmation gate (`SENSITIVE_CONTROL_RE`).
  - Uses local `qwen3:4b` with Ollama structured JSON schema (`think=False`, `temperature=0`), `[UNTRUSTED_DESKTOP_OBSERVATION]` prompt boundary, echoed role-prefix stripping, `0.82` fuzzy semantic matching threshold, bounded `max_steps=8`, `max_replans=2`, `timeout_s=60.0`, idempotent loop detection (`observe` / `highlight_control`), wrong-window protection on `type_text` / `press_shortcut`, and Guide Mode read-only blocking.
  - Wired into [core/agent.py](file:///C:/collegeproject/jarvis/core/agent.py) (`Agent.execute()`) for explicit `agent:`/`automate:`/`auto:` commands and unfamiliar multi-step desktop control goals while keeping deterministic skills and native commands first.
  - Built-in zero-install **Windows 11 WinRT OCR** (`windows_ocr_lines()`) fallback when UIA exposes sparse controls.

## Hardcoded vs. Generic Capability Matrix

| Capability | Classification | Verified Live Evidence |
| --- | --- | --- |
| Calculator `17 × 23 = 391` | App-specific visual adapter | `calc_visual_demo.gif` (`2,776.64 ms`, 7/7 `before_act=True`) |
| Notepad editor typing & readback | App-specific editor finder | Verified `'Hello, my name is Nikhil'` (`420.7 ms`) |
| `open_folder_visually`, `open_settings_visually`, `browser_search_visually` | App-specific visual workflows | `explorer_downloads_demo.gif` (`5.31 s`), `settings_display_demo.gif` (`1.35 s`) |
| `DesktopObserver` UIA inspection | **Generic control discovery** | Discovered 60 controls in Paint, 80 in Explorer, live Settings tree |
| Built-in Windows 11 WinRT OCR | **Generic OCR fallback** | `'Sound Settings Test 391'` exact match in **`638.1 ms`** |
| Paint (no dedicated adapter) | **Generic autonomous Guide** | `ok=True`, `5.72 s`, rejected `Shapes → Share`, highlighted `Brushes` (`234 ms`, `before_act=True`, `gen_paint_autonomous.gif`) |
| Disposable Explorer PDF highlight | **Generic autonomous Guide** | `ok=True`, `4.09 s`, highlighted `newest_report.pdf` (`234 ms`, `before_act=True`, `gen_explorer_disposable.gif`) |
| Cross-app Paint → Calculator | **Generic cross-app autonomous** | `ok=True`, `4.75 s`, switched to Calculator & highlighted `Equals` (`235 ms`, `before_act=True`) |
| Settings `System` → `Sound` (via generic `AutonomousAgent`, NOT `open_settings_visually`) | **Partial / Honest stop** | `loop_detected` in `13.67–14.72 s` (`System` WinUI 3 item did not expose `Invoke`/`Select`, or `qwen3:4b` repeated `observe`) |
| VS Code workflow | **Not tested** | VS Code not installed on this machine |

## Privacy & Safety

- No arbitrary LLM-generated shell execution.
- Password fields (`CurrentIsPassword`) are excluded from observation.
- Physical mouse pointer is left untouched whenever UIA invocation is supported.
- Consequential actions remain confirmation-gated and protected against wrong-window execution.
- Do not commit `data/evidence/` recordings containing personal window content; `visual_workflow_report.json` has been sanitized.
