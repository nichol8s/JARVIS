"""Tests proving strict cursor-arrival-before-action ordering and universal workflows."""

from __future__ import annotations

import threading
import time
from threading import Event

import pytest

from config.settings import Settings
from core.agent import Agent
from core.computer_use import (
    PROFILE_POLICY,
    StepTrace,
    VisualCursorCoordinator,
    invoke_uia_control,
)
from core.skills import interpret
from ui.preferences import Preferences


def _settings():
    return Settings("qwen3:8b", "http://127.0.0.1:11434", 6, "default", False, "Test prompt")


def test_execution_profiles_policies():
    coord = VisualCursorCoordinator("Visual")
    assert coord.policy()["visual_steps"] is True
    assert coord.policy()["duration_ms"] == PROFILE_POLICY["Visual"]["duration_ms"]

    coord.profile = "Teaching"
    assert coord.policy()["duration_ms"] > PROFILE_POLICY["Visual"]["duration_ms"]
    assert coord.policy()["hover_pause_s"] > 0

    coord.profile = "Fast"
    assert coord.policy()["visual_steps"] is False
    assert coord.policy()["duration_ms"] == 0


def test_cursor_arrival_event_blocks_until_arrived():
    events = []
    coord = VisualCursorCoordinator("Visual")

    def fake_move(bounds, label, mode, pulse, hwnd, dur_ms, arrived, cancelled):
        events.append(("move_start", time.monotonic()))

        def _finish():
            time.sleep(0.06)
            events.append(("arrived", time.monotonic()))
            arrived.set()

        threading.Thread(target=_finish, daemon=True).start()

    coord.on_move = fake_move
    start_ts, arr_ts, ok = coord.move_and_wait((10, 10, 50, 50), "Equals", mode="ACTION", hwnd=123, stop=Event())
    events.append(("action", time.monotonic()))
    assert ok is True
    assert [e[0] for e in events] == ["move_start", "arrived", "action"]
    assert start_ts <= arr_ts <= events[-1][1]


def test_cursor_cancel_event_aborts_cleanly():
    coord = VisualCursorCoordinator("Visual")

    def cancel_move(bounds, label, mode, pulse, hwnd, dur_ms, arrived, cancelled):
        cancelled.set()

    coord.on_move = cancel_move
    _, _, ok = coord.move_and_wait((10, 10, 50, 50), "CancelTest", mode="ACTION", hwnd=123, stop=Event())
    assert ok is False


def test_cursor_pause_and_resume():
    coord = VisualCursorCoordinator("Fast")
    coord.pause_event.clear()
    resumed = Event()

    def _run():
        coord.wait_if_paused(Event())
        resumed.set()

    t = threading.Thread(target=_run, daemon=True)
    t.start()
    time.sleep(0.08)
    assert resumed.is_set() is False
    coord.pause_event.set()
    assert resumed.wait(1.0) is True


def test_cursor_stop_while_paused_raises():
    coord = VisualCursorCoordinator("Fast")
    coord.pause_event.clear()
    stop = Event()
    stop.set()
    with pytest.raises(InterruptedError):
        coord.wait_if_paused(stop)


def test_visual_workflow_routing():
    agent = Agent(_settings(), Preferences())
    assert interpret(agent, "Open Brave and search for Python tutorials") == [
        {"tool": "visual_browser_search", "arguments": {"browser": "brave", "query": "Python tutorials"}}
    ]
    assert interpret(agent, "Open display settings") == [
        {"tool": "visual_settings", "arguments": {"topic": "display", "highlight": ""}}
    ]
    assert interpret(agent, "Show me where brightness is") == [
        {"tool": "visual_settings", "arguments": {"topic": "brightness", "highlight": "brightness"}}
    ]
    assert interpret(agent, "Open Downloads") == [
        {"tool": "fs_open_folder", "arguments": {"folder": "Downloads"}}
    ]


def test_invoke_uia_control_strict_ordering(monkeypatch):
    import sys
    import types
    import win32gui
    import pythoncom

    order = []
    monkeypatch.setattr(win32gui, "IsWindow", lambda h: True)
    monkeypatch.setattr(pythoncom, "CoInitialize", lambda: None)
    monkeypatch.setattr(pythoncom, "CoUninitialize", lambda: None)

    class _Rect:
        left, top, right, bottom = 100, 200, 180, 260

    class _El:
        CurrentIsPassword = False
        CurrentIsOffscreen = False
        CurrentIsEnabled = True
        CurrentBoundingRectangle = _Rect()

    class _Info:
        control_type = "Button"
        automation_id = "testBtn"
        name = "Test Button"
        element = _El()

    class _Ctrl:
        element_info = _Info()

        def invoke(self):
            order.append("invoke")

    class _Root:
        def descendants(self):
            return [_Ctrl()]

    class _Win:
        def wrapper_object(self):
            return _Root()

    class _Desktop:
        def __init__(self, backend="uia"):
            pass

        def window(self, handle=0):
            return _Win()

    fake_pywinauto = types.ModuleType("pywinauto")
    fake_pywinauto.Desktop = _Desktop
    monkeypatch.setitem(sys.modules, "pywinauto", fake_pywinauto)

    coord = VisualCursorCoordinator("Visual")

    def fake_move(bounds, label, mode, pulse, hwnd, dur_ms, arrived, cancelled):
        order.append("cursor_move")
        arrived.set()
        order.append("cursor_arrived")

    coord.on_move = fake_move
    coord.on_pulse = lambda kind: order.append(f"pulse:{kind}")

    trace = invoke_uia_control(999, name="Test Button", cursor=coord, stop=Event(), verify=lambda: True)
    assert trace.ok is True
    assert order == ["cursor_move", "cursor_arrived", "invoke", "pulse:click"]
    assert trace.cursor_start_ts <= trace.cursor_arrived_ts <= trace.action_ts <= trace.verified_ts
