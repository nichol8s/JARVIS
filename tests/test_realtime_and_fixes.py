"""Tests for Phase 1 fixes (Calculator, Paint, Notepad memory, screen awareness) and core.realtime."""

from __future__ import annotations

import time
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

from PIL import Image

from config.settings import load
from core.agent import Agent
from core.autonomous_loop import format_observation_for_planner
from core.computer_use import DesktopSnapshot, ObservedControl
from core.desktop_agent import DesktopAgent
from core.realtime import (
    ConversationSession,
    LiveScreenWatcher,
    ProactiveMonitor,
    RealtimeHub,
    SentenceChunker,
)
from core.skills import interpret
from tools.screen import screen_plan
from ui.preferences import Preferences


def test_screen_awareness_phrases_route_properly():
    for phrase in (
        "Check my screen and see what am I doing.",
        "What am I doing right now?",
        "What am I doing?",
        "Check my screen",
        "Read this paragraph.",
        "What changed on my screen?",
    ):
        plan = screen_plan(phrase)
        assert plan is not None and plan[0]["tool"] == "screen", f"Failed: {phrase}"


def test_format_observation_prioritizes_goal_matching_controls():
    noise = [ObservedControl(f"Item {i}", "Button", "", True, True, (0, 0, 10, 10)) for i in range(110)]
    brushes = ObservedControl("Brushes", "Button", "", True, True, (50, 50, 90, 90))
    snap = DesktopSnapshot(1, "mspaint", "Paint", 1, (0, 0, 1000, 700), [*noise, brushes])
    text = format_observation_for_planner(snap, [{"app": "mspaint", "title": "Paint"}], max_controls=20, goal="Open Paint and show me the Brushes menu")
    assert "[Button] Brushes" in text


def test_notepad_cross_app_task_memory_uses_verified_result_or_refuses(monkeypatch):
    agent = Agent(load(), Preferences(agent=True, launch=True, automation=True, visual_execution=False))
    assert interpret(agent, "write the result in Notepad") == [{"tool": "write_last_result_notepad", "arguments": {}}]

    # Without a verified prior result, refuse honestly instead of inventing a value.
    res_empty = agent.execute("write the result in Notepad", Mock(), lambda _: None)
    assert "don't have a verified" in str(res_empty).lower()

    # With a verified Calculator result, write that exact value into Notepad.
    agent.desktop_agent.record_verified_result("Calculator", "calculate", "391", app_name="Calculator")
    captured = {}
    monkeypatch.setattr("tools.computer.ComputerController.notepad", lambda self, val, cursor=None: (captured.setdefault("val", val), "I verified the text in Notepad.")[1])
    res_ok = agent.execute("write the result in Notepad", Mock(), lambda _: None)
    assert captured["val"] == "391"
    assert "391" in str(res_ok)


def test_conversation_session_timeout_and_reset():
    sess = ConversationSession(enabled=True, timeout_s=5.0)
    assert sess.needs_wake_word() is True
    sess.start()
    assert sess.needs_wake_word() is False
    sess.record_turn()
    assert sess.turns == 1
    assert sess.remaining_s() > 0
    sess.end()
    assert sess.needs_wake_word() is True


def test_sentence_chunker_streams_filters_think_json_and_duplicates():
    ch = SentenceChunker(min_chars=12)
    out = []
    out.extend(ch.feed("<think>internal plan here.</think>"))
    out.extend(ch.feed('{"tool": "calculator", "arguments": {}}\n'))
    out.extend(ch.feed("Calculator is open and ready. "))
    out.extend(ch.feed("Calculator is open and ready. "))
    out.extend(ch.feed("The result is 391."))
    out.extend(ch.flush())
    assert out == ["Calculator is open and ready.", "The result is 391."]


def test_proactive_monitor_opt_in_and_cooldown():
    notices = []
    pm = ProactiveMonitor(enabled=False, cooldown_s=30.0)
    pm.on_notice = notices.append
    assert pm.inspect_window_change("app", "Fatal Error") is None

    pm.enabled = True
    assert pm.inspect_window_change("app", "Normal Document") is None
    first = pm.inspect_window_change("app", "Build Failed - Error")
    second = pm.inspect_window_change("app", "Build Failed - Error")
    assert first is not None and second is None
    assert len(notices) == 1


def test_realtime_hub_frame_dedup_and_cancel():
    cancelled = []
    hub = RealtimeHub(cancel_callbacks=[lambda: cancelled.append(True)])
    img_a = Image.new("RGB", (64, 64), (10, 20, 30))
    img_b = Image.new("RGB", (64, 64), (10, 20, 30))
    img_c = Image.new("RGB", (64, 64), (240, 240, 240))
    assert hub.should_analyze_frame(img_a) is True
    assert hub.should_analyze_frame(img_b) is False
    assert hub.should_analyze_frame(img_c) is True
    hub.cancel_all()
    assert cancelled == [True]
    hub.shutdown()


def test_realtime_preferences_defaults_are_privacy_safe():
    p = Preferences()
    assert p.live_conversation is True
    assert p.live_screen_awareness is False
    assert p.proactive_assistance is False
    assert p.visual_execution is True
    assert p.execution_profile == "Visual"


def test_desktop_agent_task_context_expiry():
    da = DesktopAgent()
    da.record_verified_result("Calculator", "calculate", "391", app_name="Calculator")
    assert da.get_verified_result() == "391"
    da.task_context.updated_at = time.time() - 700
    assert da.get_verified_result() is None


def test_live_screen_watcher_starts_and_stops_cleanly():
    watcher = LiveScreenWatcher(enabled=False, poll_ms=250)
    watcher.start()
    time.sleep(0.05)
    watcher.stop()
    assert watcher.enabled is False
