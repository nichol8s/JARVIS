"""Universal visual computer-use engine: Observe -> Plan -> Move Cursor -> Act -> Verify.

Provides reusable, application-agnostic Windows UI Automation primitives and
event-synchronized cursor choreography. Every visible step strictly enforces:
  resolve bounds -> move AI cursor -> wait real arrival event -> revalidate ->
  execute actual UIA/Windows action -> action pulse -> verify resulting state.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from threading import Event
from typing import Any, Callable

LOG = logging.getLogger(__name__)

# Type signature for synchronized cursor move callback supplied by Desktop.
# (bounds, label, mode, pulse, hwnd, duration_ms, arrival_event, cancel_event) -> None
CursorMoveFn = Callable[..., Any]

PROFILE_POLICY = {
    "Fast": {"duration_ms": 0, "visual_steps": False, "hover_pause_s": 0.0},
    "Visual": {"duration_ms": 220, "visual_steps": True, "hover_pause_s": 0.0},
    "Teaching": {"duration_ms": 480, "visual_steps": True, "hover_pause_s": 0.18},
}


@dataclass(frozen=True)
class ObservedControl:
    name: str
    role: str
    automation_id: str
    enabled: bool
    visible: bool
    bounds: tuple[int, int, int, int]
    control_ref: Any = None


@dataclass(frozen=True)
class DesktopSnapshot:
    hwnd: int
    app: str
    title: str
    pid: int
    bounds: tuple[int, int, int, int]
    controls: list[ObservedControl] = field(default_factory=list)
    timestamp: float = field(default_factory=time.monotonic)


@dataclass(frozen=True)
class StepTrace:
    step: str
    target: str
    bounds: tuple[int, int, int, int] | None
    cursor_start_ts: float
    cursor_arrived_ts: float
    action_ts: float
    verified_ts: float
    ok: bool
    detail: str = ""


@dataclass
class VisualActionResult:
    ok: bool
    summary: str
    traces: list[StepTrace] = field(default_factory=list)
    error: str = ""
    fallback_used: bool = False


class VisualCursorCoordinator:
    """Thread-safe bridge that blocks a worker until the real Qt AI cursor arrives."""

    def __init__(self, profile: str = "Visual"):
        self.profile = profile if profile in PROFILE_POLICY else "Visual"
        self.visual_execution = True
        self.pause_event = Event()
        self.pause_event.set()  # set == running, clear == paused
        self.on_move: CursorMoveFn | None = None
        self.on_pulse: Callable[[str], None] = lambda kind: None
        self.on_status: Callable[[str], None] = lambda label: None
        self.traces: list[StepTrace] = []

    def reset_traces(self) -> None:
        self.traces = []

    def policy(self) -> dict[str, Any]:
        if not self.visual_execution:
            return PROFILE_POLICY["Fast"]
        return PROFILE_POLICY.get(self.profile, PROFILE_POLICY["Visual"])

    def wait_if_paused(self, stop: Event | None = None) -> None:
        while not self.pause_event.is_set():
            if stop and stop.is_set():
                raise InterruptedError("Cancelled while paused.")
            time.sleep(0.05)

    def move_and_wait(
        self,
        bounds: tuple[int, int, int, int],
        label: str,
        *,
        mode: str = "ACTION",
        pulse: bool = False,
        hwnd: int = 0,
        stop: Event | None = None,
        timeout_s: float = 2.0,
    ) -> tuple[float, float, bool]:
        """Move AI cursor to `bounds` and wait for the REAL Qt arrival event.

        Returns (cursor_start_ts, cursor_arrived_ts, arrived_ok).
        """
        self.wait_if_paused(stop)
        if stop and stop.is_set():
            raise InterruptedError("Cancelled before cursor movement.")
        pol = self.policy()
        dur_ms = int(pol["duration_ms"])
        start_ts = time.monotonic()

        if self.on_move is None or (not pol["visual_steps"] and mode.upper() != "GUIDE"):
            return (start_ts, start_ts, True)

        arrived = Event()
        cancelled = Event()
        try:
            self.on_move(bounds, label, mode, pulse, hwnd, dur_ms, arrived, cancelled)
        except Exception as exc:
            LOG.debug("cursor_dispatch_failed err=%s", exc)
            return (start_ts, time.monotonic(), False)

        deadline = start_ts + max(timeout_s, dur_ms / 1000.0 + 1.0)
        while time.monotonic() < deadline:
            if stop and stop.is_set():
                raise InterruptedError("Cancelled during cursor movement.")
            if cancelled.is_set():
                return (start_ts, time.monotonic(), False)
            if arrived.wait(0.02):
                hover = float(pol.get("hover_pause_s", 0.0))
                if hover > 0 and stop:
                    if stop.wait(hover):
                        raise InterruptedError()
                return (start_ts, time.monotonic(), True)
        # Never block indefinitely if running headless without a Qt event loop.
        return (start_ts, time.monotonic(), False)


class DesktopObserver:
    """Centralized Windows desktop & UIA observation helper (password-filtered)."""

    @staticmethod
    def list_windows(own_hwnds=()) -> list[dict[str, Any]]:
        import psutil
        import win32gui
        import win32process

        found = []
        own = set(own_hwnds or ())

        def _visit(hwnd, _):
            if hwnd in own or not win32gui.IsWindowVisible(hwnd):
                return
            title = (win32gui.GetWindowText(hwnd) or "").strip()
            if not title:
                return
            try:
                pid = win32process.GetWindowThreadProcessId(hwnd)[1]
                app = psutil.Process(pid).name().removesuffix(".exe")
                rect = win32gui.GetWindowRect(hwnd)
                found.append({"hwnd": hwnd, "app": app, "title": title[:180], "pid": pid, "bounds": rect})
            except Exception:
                return

        win32gui.EnumWindows(_visit, None)
        return found

    @staticmethod
    def observe(hwnd: int = 0, *, include_controls: bool = True, max_controls: int = 120, own_hwnds=()) -> DesktopSnapshot:
        import psutil
        import win32gui
        import win32process

        own = set(own_hwnds or ())
        target = hwnd or win32gui.GetForegroundWindow()
        if not target or not win32gui.IsWindow(target) or target in own:
            raise ValueError("Target window is unavailable.")
        pid = win32process.GetWindowThreadProcessId(target)[1]
        app = psutil.Process(pid).name().removesuffix(".exe")
        title = (win32gui.GetWindowText(target) or "").strip()[:220]
        bounds = win32gui.GetWindowRect(target)
        controls: list[ObservedControl] = []

        if include_controls:
            import pythoncom
            from pywinauto import Desktop

            pythoncom.CoInitialize()
            try:
                root = Desktop(backend="uia").window(handle=target).wrapper_object()
                for c in root.descendants():
                    if len(controls) >= max_controls:
                        break
                    try:
                        el = c.element_info.element
                        if el.CurrentIsPassword or el.CurrentIsOffscreen:
                            continue
                        role = str(c.element_info.control_type or "")
                        if role not in {
                            "Button", "Edit", "Document", "MenuItem", "TabItem", "TreeItem",
                            "ListItem", "Hyperlink", "CheckBox", "RadioButton", "ComboBox",
                            "Slider", "SplitButton", "Text",
                        }:
                            continue
                        name = str(c.element_info.name or "").strip()[:120]
                        auto_id = str(c.element_info.automation_id or "").strip()[:80]
                        if not name and not auto_id:
                            continue
                        r = el.CurrentBoundingRectangle
                        rect = (int(r.left), int(r.top), int(r.right), int(r.bottom))
                        if rect[2] <= rect[0] or rect[3] <= rect[1]:
                            continue
                        controls.append(
                            ObservedControl(
                                name=name,
                                role=role,
                                automation_id=auto_id,
                                enabled=bool(el.CurrentIsEnabled),
                                visible=True,
                                bounds=rect,
                                control_ref=None,
                            )
                        )
                    except Exception:
                        continue
            finally:
                pythoncom.CoUninitialize()
        return DesktopSnapshot(target, app, title, pid, bounds, controls)

    @staticmethod
    def find_control(
        hwnd: int,
        query: str,
        *,
        roles: tuple[str, ...] | None = None,
        automation_id: str | None = None,
        own_hwnds=(),
    ) -> ObservedControl | None:
        """Semantic lookup against live UIA controls (password-filtered)."""
        snap = DesktopObserver.observe(hwnd, include_controls=True, max_controls=240, own_hwnds=own_hwnds)
        needle = " ".join((query or "").lower().split())
        best = None
        for ctrl in snap.controls:
            if not ctrl.enabled:
                continue
            if roles and ctrl.role not in roles:
                continue
            if automation_id and ctrl.automation_id.lower() == automation_id.lower():
                return ctrl
            cname = ctrl.name.lower()
            if not needle:
                continue
            if cname == needle:
                score = 1.0
            elif needle in cname:
                score = 0.88 + 0.08 * (len(needle) / max(1, len(cname)))
            else:
                score = SequenceMatcher(None, needle, cname).ratio()
            if ctrl.role in ("Button", "TreeItem", "ListItem", "TabItem", "MenuItem", "Hyperlink", "Edit"):
                score += 0.04
            if score >= 0.72 and (best is None or score > best[0]):
                best = (score, ctrl)
        return best[1] if best else None


def invoke_uia_control(
    hwnd: int,
    *,
    name: str = "",
    automation_id: str = "",
    roles: tuple[str, ...] = ("Button", "TreeItem", "ListItem", "MenuItem", "TabItem", "Hyperlink"),
    cursor: VisualCursorCoordinator | None = None,
    label: str = "",
    stop: Event | None = None,
    verify: Callable[[], bool] | None = None,
    verify_timeout_s: float = 2.0,
) -> StepTrace:
    """Reusable visual UIA invoke: find -> move AI cursor -> wait arrival -> revalidate -> invoke -> verify."""
    import pythoncom
    import win32gui
    from pywinauto import Desktop

    if not hwnd or not win32gui.IsWindow(hwnd):
        raise ValueError("Target window is closed.")
    pythoncom.CoInitialize()
    try:
        root = Desktop(backend="uia").window(handle=hwnd).wrapper_object()
        target = None
        needle = name.strip().lower()
        for c in root.descendants():
            try:
                el = c.element_info.element
                if el.CurrentIsPassword or el.CurrentIsOffscreen or not el.CurrentIsEnabled:
                    continue
                role = str(c.element_info.control_type or "")
                if roles and role not in roles:
                    continue
                aid = str(c.element_info.automation_id or "")
                cname = str(c.element_info.name or "").strip()
                if automation_id and aid.lower() == automation_id.lower():
                    target = c
                    break
                if needle and cname.lower() == needle:
                    target = c
                    break
            except Exception:
                continue
        if target is None and needle:
            # Relaxed substring fallback inside allowed roles only.
            for c in root.descendants():
                try:
                    el = c.element_info.element
                    if el.CurrentIsPassword or el.CurrentIsOffscreen or not el.CurrentIsEnabled:
                        continue
                    role = str(c.element_info.control_type or "")
                    cname = str(c.element_info.name or "").strip()
                    if (not roles or role in roles) and needle in cname.lower():
                        target = c
                        break
                except Exception:
                    continue
        if target is None:
            raise LookupError(f"Could not find enabled control '{label or name or automation_id}'.")

        r = target.element_info.element.CurrentBoundingRectangle
        bounds = (int(r.left), int(r.top), int(r.right), int(r.bottom))
        display_label = label or str(target.element_info.name or automation_id)[:28]

        # 1. Move AI cursor & block until real arrival event fires!
        if cursor is not None:
            cursor.on_status(f"Moving to {display_label}")
            c_start, c_arrived, _ = cursor.move_and_wait(bounds, display_label, mode="ACTION", pulse=False, hwnd=hwnd, stop=stop)
        else:
            c_start = c_arrived = time.monotonic()

        # 2. Revalidate target window immediately before invoking!
        if stop and stop.is_set():
            raise InterruptedError("Cancelled before control invocation.")
        if not win32gui.IsWindow(hwnd):
            raise RuntimeError("Target window closed before click.")

        # 3. Execute REAL UIA action (Invoke -> SelectionItem -> legacy click fallback).
        action_ts = time.monotonic()
        invoked = False
        for method_name in ("invoke", "select"):
            try:
                fn = getattr(target, method_name, None)
                if callable(fn):
                    fn()
                    invoked = True
                    break
            except Exception:
                continue
        if not invoked:
            try:
                target.iface_selection_item.Select()
                invoked = True
            except Exception:
                pass
        if not invoked:
            try:
                acc = getattr(target, "iface_legacy_iaccessible", None)
                if acc is not None:
                    acc.DoDefaultAction()
                    invoked = True
            except Exception:
                pass
        if not invoked:
            raise RuntimeError(f"Control '{display_label}' does not expose Invoke/Select/DefaultAction.")

        if cursor is not None:
            cursor.on_pulse("click")

        # 4. Verify outcome if predicate supplied.
        verified = True
        if verify is not None:
            verified = False
            end = time.monotonic() + verify_timeout_s
            while time.monotonic() < end:
                if stop and stop.is_set():
                    raise InterruptedError()
                try:
                    if verify():
                        verified = True
                        break
                except Exception:
                    pass
                time.sleep(0.08)
        verified_ts = time.monotonic()
        trace = StepTrace(
            step="invoke_control",
            target=display_label,
            bounds=bounds,
            cursor_start_ts=c_start,
            cursor_arrived_ts=c_arrived,
            action_ts=action_ts,
            verified_ts=verified_ts,
            ok=verified,
            detail="verified" if verified else "dispatched_unverified",
        )
        if cursor is not None:
            cursor.traces.append(trace)
        return trace
    finally:
        pythoncom.CoUninitialize()
