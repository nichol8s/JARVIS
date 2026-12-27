# Independent JARVIS AI Cursor Architecture

Implemented in [tools/ai_cursor.py](file:///C:/collegeproject/jarvis/tools/ai_cursor.py) and wired into [ui/desktop.py](file:///C:/collegeproject/jarvis/ui/desktop.py) and [core/desktop_agent.py](file:///C:/collegeproject/jarvis/core/desktop_agent.py).

## Design Principle

Windows provides one hardware mouse pointer. JARVIS **never** pretends to have a second OS pointer and **never** fights the user's normal mouse. Instead, the AI cursor is a dedicated **transparent, non-activating, click-through PySide6 overlay** (`AICursorOverlay`) paired with [HighlightOverlay](file:///C:/collegeproject/jarvis/tools/highlight.py):

- Win32 extended styles: `WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW`
- Qt window flags: `Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus`
- Compact `190×110` floating surface (zero full-screen layered GPU repaint overhead)
- Excluded from JARVIS screen capture and UIA probes via `own_hwnds`

## Visual Language (Matches Aurora Glass)

- Luminous cyan / ice-blue angled pointer arrow (`#e8fbff` fill, accent stroke)
- Soft radial halo around the tip
- Optional compact dark obsidian pill label (`#0d121c` fill, accent border, crisp white text)
- Controlled fading motion trail (`deque(maxlen=10)`, `0.28 s` fade)
- Orbiting scan arc in **GUIDE** mode (never clicks or pulses)
- Expanding click pulse ring on verified **ACTION** / window launches
- Smooth frame-rate-independent cubic ease-in-out movement (`Fast: 210 ms`, `Normal: 360 ms`, `Slow: 560 ms`)

## Multi-Monitor & DPI Coordinate Mapping

`map_physical_to_logical(px, py)` resolves the target display via Win32 `MonitorFromPoint` + `GetMonitorInfo`, matches the corresponding `QScreen` by device name, and scales offsets relative to the monitor origin using `devicePixelRatio()`. Handles secondary monitors and negative virtual desktop coordinates cleanly.

## Window Tracking & Safety Invalidation

When `demonstrate(..., hwnd=target)` runs, `AICursorOverlay` records the target `hwnd` and its initial window rectangle. On every animation tick it verifies:
1. `win32gui.IsWindow(hwnd)` is still true.
2. Window is not minimized (`not IsIconic(hwnd)`).
3. Window rectangle has not moved or resized.
4. Target window has not lost foreground focus to another app.

If any check fails — or on `Escape`, `Emergency Stop`, `dismiss()`, or `shutdown()` — `cancel()` immediately stops the `QTimer` and hides the cursor.

## Arrival-Event Synchronization (No Fake Sleeps)

`AICursorOverlay.demonstrate(..., arrival_event=..., cancel_event=...)` sets `arrival_event` on the exact frame the animation reaches `raw_t >= 1.0`. `VisualCursorCoordinator.move_and_wait()` blocks the action worker until that real Qt event arrives (or cancels cleanly if the window moves/closes/loses focus). Every step records `StepTrace(cursor_start_ts, cursor_arrived_ts, action_ts, verified_ts)` proving `cursor_arrived_ts <= action_ts`.

Verified live across all 7 Calculator buttons (`Clear`, `One`, `Seven`, `Multiply by`, `Two`, `Three`, `Equals`) and File Explorer `Downloads` navigation (`before_act=True`, `ok=True`). See [UNIVERSAL_COMPUTER_USE.md](UNIVERSAL_COMPUTER_USE.md).

## Configuration

Available in **Settings → Agents**:
- `ai_cursor_enabled` (default: `True`)
- `ai_cursor_speed` (`Fast` / `Normal` / `Slow`, default: `Normal`)
- `ai_cursor_label` (default: `True`)

## Honesty Guarantee

The virtual cursor **only** moves to verified UIA/Win32 bounds (`Calculator`, `Equals`, active `Notepad` editor, verified browser address bar). It never animates fictional Start menu clicks or reports success based on animation alone.
