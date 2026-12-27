"""Generalization, safety, replanning, and loop-detection tests for AutonomousAgent."""

from __future__ import annotations

import json
from threading import Event

import pytest

from core.autonomous_loop import (
    AutonomousAgent,
    PlannedAction,
    format_observation_for_planner,
    parse_llm_action,
    semantic_find_control,
    validate_action,
)
from core.computer_use import DesktopSnapshot, ObservedControl, VisualCursorCoordinator


def _snap(app="Settings", title="Settings", controls=()):
    return DesktopSnapshot(hwnd=100, app=app, title=title, pid=1, bounds=(0, 0, 1000, 700), controls=list(controls))


def test_validate_action_blocks_arbitrary_shell_and_unsafe_shortcuts():
    with pytest.raises(ValueError, match="Unsupported action"):
        validate_action({"action": "run_powershell", "target": "rm -rf /"})
    with pytest.raises(ValueError, match="Shortcut not permitted"):
        validate_action({"action": "press_shortcut", "target": "", "keys": "alt+f4"})
    with pytest.raises(ValueError, match="Shortcut not permitted"):
        validate_action({"action": "press_shortcut", "target": "", "keys": "win+r"})
    assert validate_action({"action": "press_shortcut", "target": "", "keys": "ctrl+t"}).keys == "ctrl+t"
    assert validate_action({"action": "scroll", "target": "", "direction": "down"}).direction == "down"


def test_parse_llm_action_strips_thinking_and_fences():
    raw = '<think>need to click sound</think>\n```json\n{"action": "click_control", "target": "Sound", "role": "ListItem"}\n```'
    act = parse_llm_action(raw)
    assert act.action == "click_control"
    assert act.target == "Sound"
    assert act.role == "ListItem"


def test_semantic_find_control_matches_natural_names():
    snap = _snap(
        controls=[
            ObservedControl("Home", "ListItem", "", True, True, (10, 10, 100, 40)),
            ObservedControl("System", "ListItem", "", True, True, (10, 50, 100, 80)),
            ObservedControl("Bluetooth & devices", "ListItem", "", True, True, (10, 90, 160, 120)),
            ObservedControl("Sound settings", "Button", "", True, True, (200, 120, 360, 160)),
        ]
    )
    assert semantic_find_control(snap, "bluetooth").name == "Bluetooth & devices"
    assert semantic_find_control(snap, "sound", role_hint="Button").name == "Sound settings"
    assert semantic_find_control(snap, "nonexistent xyz widget") is None


def test_autonomous_loop_replans_and_completes_unseen_workflow(monkeypatch):
    cursor = VisualCursorCoordinator("Fast")
    aa = AutonomousAgent(cursor, max_steps=6, max_replans=2)
    calls = []

    class _FakeProvider:
        def __init__(self):
            self.i = 0
            self.replies = [
                '{"action": "click_control", "target": "MissingControl"}',
                '{"action": "click_control", "target": "System"}',
                '{"action": "highlight_control", "target": "Sound"}',
                '{"action": "done", "target": "", "summary": "Located Sound under System."}',
            ]

        def stream(self, messages, **kw):
            r = self.replies[self.i]
            self.i += 1
            return iter([r])

    def _fake_exec(act, hwnd, stop, guide_only, ask, own_hwnds=()):
        calls.append(act.target or act.action)
        if act.target == "MissingControl":
            return False, hwnd, "Control not found", None
        return True, hwnd, f"OK:{act.target}", None

    monkeypatch.setattr(aa, "_execute_step", _fake_exec)
    from core.computer_use import DesktopObserver

    monkeypatch.setattr(DesktopObserver, "list_windows", lambda own=(): [{"hwnd": 100, "app": "Settings", "title": "Settings"}])
    monkeypatch.setattr(DesktopObserver, "observe", lambda *a, **kw: _snap())

    res = aa.run("Open System and locate Sound", _FakeProvider(), hwnd=100, stop=Event())
    assert res.ok is True
    assert res.replans == 1
    assert calls == ["MissingControl", "System", "Sound"]


def test_classify_autonomous_intent_filters_correctly():
    from core.autonomous_loop import classify_autonomous_intent

    assert classify_autonomous_intent("agent: Open Paint and locate Brushes") == "Open Paint and locate Brushes"
    assert classify_autonomous_intent("Open Windows Settings, navigate to System and locate Sound") is not None
    assert classify_autonomous_intent("Open Downloads, sort by date and identify the newest PDF") is not None
    assert classify_autonomous_intent("Open a new browser tab and navigate to example.com") is not None
    assert classify_autonomous_intent("Open Calculator") is None
    assert classify_autonomous_intent("Who is Mahatma Gandhi?") is None
    assert classify_autonomous_intent("Draft an email to bob@example.com saying hi") is None


def test_agent_execute_routes_unseen_multistep_to_autonomous_loop(monkeypatch):
    from config.settings import load
    from core.agent import Agent
    from core.autonomous_loop import AutonomousResult
    from ui.preferences import Preferences

    agent = Agent(load(), Preferences(agent=True, default_interaction_mode="ACTION"))
    captured = {}

    def _fake_run(goal, provider, **kw):
        captured["goal"] = goal
        captured["guide_only"] = kw.get("guide_only")
        captured["model"] = getattr(provider, "model", "")
        return AutonomousResult(True, "Located Sound under System.", 3, 0)

    monkeypatch.setattr(agent.autonomous, "run", _fake_run)
    res = agent.execute("agent: Open Settings, navigate to System and locate Sound", None, lambda _: None)
    assert res == "Located Sound under System."
    assert captured["goal"] == "Open Settings, navigate to System and locate Sound"
    assert captured["guide_only"] is False

    # Disabled agent setting blocks autonomous routing.
    agent.prefs.agent = False
    denied = agent.execute("agent: Open Settings", None, lambda _: None)
    assert "disabled" in denied.lower()

    # Guide mode forces guide_only=True when apply_native_mode is set.
    agent.prefs.agent = True
    agent.desktop_agent.set_mode("GUIDE")
    agent.execute("agent: Highlight Brushes in Paint", None, lambda _: None)
    assert captured["guide_only"] is True


def test_autonomous_type_and_shortcut_enforce_wrong_window_protection(monkeypatch):
    import win32gui

    aa = AutonomousAgent(VisualCursorCoordinator("Fast"), enable_ocr_fallback=False)
    monkeypatch.setattr(win32gui, "IsWindow", lambda h: True)
    monkeypatch.setattr(win32gui, "GetForegroundWindow", lambda: 999)
    monkeypatch.setattr(
        "core.computer_use.DesktopObserver.observe",
        lambda *a, **kw: _snap(app="Notepad", title="Untitled"),
    )
    ok_type, _, msg_type, _ = aa._execute_step(
        PlannedAction("type_text", target="editor", text="hello"),
        100,
        Event(),
        guide_only=False,
        ask=lambda *a: "once",
    )
    assert ok_type is False
    assert "lost focus" in msg_type.lower()

    ok_key, _, msg_key, _ = aa._execute_step(
        PlannedAction("press_shortcut", keys="ctrl+t"),
        100,
        Event(),
        guide_only=False,
        ask=lambda *a: "once",
    )
    assert ok_key is False
    assert "lost focus" in msg_key.lower()


def test_windows_ocr_lines_parses_powershell_json(monkeypatch):
    from types import SimpleNamespace
    from PIL import Image
    import core.autonomous_loop as al

    monkeypatch.setattr("PIL.ImageGrab.grab", lambda bbox, all_screens=True: Image.new("RGB", (200, 100)))
    monkeypatch.setattr(
        al.subprocess,
        "run",
        lambda *a, **kw: SimpleNamespace(
            returncode=0,
            stdout='[{"text":"Sound","l":10,"t":20,"r":80,"b":40}]',
        ),
    )
    items = al.windows_ocr_lines((100, 50, 300, 150))
    assert len(items) == 1
    assert items[0].role == "OCRText"
    assert items[0].name == "Sound"
    assert items[0].bounds == (110, 70, 180, 90)


def test_step_trace_ordering_invariant():
    import time
    from core.computer_use import StepTrace

    t0 = time.monotonic()
    tr = StepTrace("click_control", "System", (0, 0, 100, 40), t0, t0 + 0.2, t0 + 0.21, t0 + 0.3, True, "verified")
    assert tr.cursor_start_ts <= tr.cursor_arrived_ts <= tr.action_ts <= tr.verified_ts


def test_validate_action_strips_echoed_role_prefix_and_no_shapes_to_share():
    act = validate_action({"action": "click_control", "target": "ListItem: System"})
    assert act.target == "System"
    assert act.role == "ListItem"

    snap = _snap(controls=[ObservedControl("Share", "Button", "", True, True, (10, 10, 60, 40))])
    assert semantic_find_control(snap, "Shapes") is None


def test_autonomous_loop_stops_repeated_highlight_and_observe_loops(monkeypatch):
    from core.computer_use import DesktopObserver

    monkeypatch.setattr(DesktopObserver, "list_windows", lambda own=(): [])
    monkeypatch.setattr(DesktopObserver, "observe", lambda *a, **kw: _snap())

    # Repeated successful highlight_control completes cleanly instead of burning step budget.
    class _RepeatHighlight:
        def stream(self, *a, **kw):
            return iter(['{"action": "highlight_control", "target": "Brushes"}'])

    aa = AutonomousAgent(VisualCursorCoordinator("Fast"), max_steps=6, enable_ocr_fallback=False)
    monkeypatch.setattr(aa, "_execute_step", lambda *a, **kw: (True, 100, "Here is Brushes.", None))
    res = aa.run("Highlight Brushes", _RepeatHighlight(), hwnd=100, stop=Event())
    assert res.ok is True
    assert res.steps_taken == 2
    assert "Brushes" in res.summary

    # Repeated observe loop terminates cleanly with loop_detected.
    class _RepeatObserve:
        def stream(self, *a, **kw):
            return iter(['{"action": "observe", "target": "Settings"}'])

    res2 = aa.run("Find Sound", _RepeatObserve(), hwnd=100, stop=Event())
    assert res2.ok is False
    assert res2.error == "loop_detected"


def test_autonomous_loop_detects_repeated_failure(monkeypatch):
    cursor = VisualCursorCoordinator("Fast")
    aa = AutonomousAgent(cursor, max_steps=6, max_replans=3)

    class _StuckProvider:
        def stream(self, *a, **kw):
            return iter(['{"action": "click_control", "target": "BrokenBtn"}'])

    monkeypatch.setattr(aa, "_execute_step", lambda *a, **kw: (False, 100, "Not found", None))
    from core.computer_use import DesktopObserver

    monkeypatch.setattr(DesktopObserver, "list_windows", lambda own=(): [])
    monkeypatch.setattr(DesktopObserver, "observe", lambda *a, **kw: _snap())

    res = aa.run("Click BrokenBtn", _StuckProvider(), hwnd=100, stop=Event())
    assert res.ok is False
    assert res.error == "loop_detected"


def test_autonomous_loop_guide_mode_blocks_mutating_actions():
    aa = AutonomousAgent(VisualCursorCoordinator("Fast"))
    ok, _, msg, _ = aa._execute_step(
        PlannedAction("open_app", target="notepad"), 0, Event(), guide_only=True, ask=lambda *a: "deny"
    )
    assert ok is False
    assert "Guide Mode" in msg


def test_autonomous_loop_sensitive_click_requires_confirmation(monkeypatch):
    aa = AutonomousAgent(VisualCursorCoordinator("Fast"))
    import win32gui

    monkeypatch.setattr(win32gui, "IsWindow", lambda h: True)
    ok, _, msg, _ = aa._execute_step(
        PlannedAction("click_control", target="Delete File"), 100, Event(), guide_only=False, ask=lambda *a: "deny"
    )
    assert ok is False
    assert "declined" in msg.lower()


def test_format_observation_is_compact_and_safe():
    text = format_observation_for_planner(
        _snap(controls=[ObservedControl("Sound", "ListItem", "", True, True, (0, 0, 100, 30))]),
        [{"app": "Settings", "title": "Settings"}],
    )
    assert "Active window: Settings" in text
    assert "[ListItem] Sound" in text
