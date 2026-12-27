"""Regression tests reproducing every personal acceptance testing failure + AI cursor tests."""

from __future__ import annotations

from threading import Event
from types import SimpleNamespace

import pytest

from config.settings import Settings
from core.agent import Agent
from core.assistant import Assistant
from core.desktop_agent import DesktopAgent, _extract_target_query, classify_desktop_intent
from core.skills import interpret
from providers.freefall import FreefallAdapter
from tools.ai_cursor import ease_in_out_cubic, map_physical_to_logical
from tools.computer import find_notepad_editor
from tools.registry import Refused
from tools.screen import ScreenContext


def _settings():
    return Settings("qwen3:8b", "http://127.0.0.1:11434", 6, "default", False, "Test prompt")


def _prefs():
    from ui.preferences import Preferences

    p = Preferences()
    p.ai_cursor_enabled = True
    p.highlight_enabled = True
    return p


def test_equals_guide_paraphrases_and_concise_reply(monkeypatch):
    for phrase in (
        "Show me where the equals button is.",
        "Show me the equals button",
        "Point to the equal button",
        "Where is the equals sign?",
        "Can you show me where the equals button is?",
    ):
        intent = classify_desktop_intent(phrase)
        assert intent is not None and intent[0] == "guide", phrase
        assert _extract_target_query(phrase).lower() == "equals", phrase

    da = DesktopAgent(FreefallAdapter(), default_mode="GUIDE")
    cursor_calls = []
    hl_calls = []
    da.on_cursor = lambda b, l, m, p, h: cursor_calls.append((b, l, m, p, h))
    da.on_highlight = lambda b, l, m: hl_calls.append((b, l, m))
    monkeypatch.setattr(da, "_resolve_guide_window", lambda hwnd, q, sm: ScreenContext(555, "ApplicationFrameHost", "Calculator"))
    import tools.screen as scr

    monkeypatch.setattr(
        scr,
        "find_element",
        lambda hwnd, q, own_hwnds=(): {"id": 1, "role": "Button", "name": "Equals", "enabled": True, "rect": (100, 200, 180, 260)},
    )
    res = da.guide("Show me where the equals button is.", SimpleNamespace(target=999, own_hwnds=set()), None, _prefs(), Event())
    assert res.text == "Here is the equals button."
    assert res.highlight_bounds == (100, 200, 180, 260)
    assert len(hl_calls) == 1
    assert len(cursor_calls) == 1
    assert cursor_calls[0][2] == "GUIDE"
    assert cursor_calls[0][3] is False  # Never pulse/click in GUIDE mode


def test_empty_and_malformed_planner_return_actionable_errors():
    agent = Agent(_settings(), _prefs())

    class _EmptyProvider:
        def stream(self, *a, **kw):
            return iter(["[]"])

    class _MalformedProvider:
        def stream(self, *a, **kw):
            return iter(["<think>hmm</think>\nnot json at all"])

    class _TooLongProvider:
        def stream(self, *a, **kw):
            import json
            return iter([json.dumps([{"tool": "system", "arguments": {}}] * 12)])

    r_empty = agent.execute("open something and do impossible magic", _EmptyProvider(), lambda *_: None)
    assert "empty or exceeds" not in str(r_empty).lower()
    assert "supported desktop actions" in str(r_empty).lower()

    r_bad = agent.execute("open something and do impossible magic", _MalformedProvider(), lambda *_: None)
    assert "safe action plan" in str(r_bad).lower()

    r_long = agent.execute("open something and do impossible magic", _TooLongProvider(), lambda *_: None)
    assert "12 steps" in str(r_long).lower()


def test_natural_paraphrases_route_deterministically():
    agent = Agent(_settings(), _prefs())
    assert interpret(agent, "Open Notepad and type Hello, my name is Nikhil.") == [
        {"tool": "notepad_type", "arguments": {"text": "Hello, my name is Nikhil"}}
    ]
    assert interpret(agent, "Multiply 17 into 23") == [
        {"tool": "calculator", "arguments": {"expression": "17 * 23"}}
    ]
    assert interpret(agent, "Calculate 17 times 23") == [
        {"tool": "calculator", "arguments": {"expression": "17 times 23"}}
    ]
    assert interpret(agent, "Now multiply 17 by 23") == [
        {"tool": "calculator", "arguments": {"expression": "17 * 23"}}
    ]


def test_verified_result_grounding_ignores_llm_and_untrusted_screen():
    a = Assistant(_settings(), SimpleNamespace(stream=lambda *a, **kw: (_ for _ in ()).throw(AssertionError("LLM must not be called"))))
    a.agent.prefs = _prefs()
    a.agent.desktop_agent.record_verified_result("Calculator", "calculate", "391", app_name="Calculator")
    out = "".join(a.reply("What was the result?"))
    assert out == "391."


def test_find_notepad_editor_prefers_notepadtextbox_over_search_field(monkeypatch):
    import win32gui

    monkeypatch.setattr(win32gui, "IsWindow", lambda h: True)

    def _enum(hwnd, cb, _):
        # 101 = small search Edit (unrelated parent), 202 = real Windows 11 RichEditD2DPT under NotepadTextBox
        cb(101, None)
        cb(202, None)

    monkeypatch.setattr(win32gui, "EnumChildWindows", _enum)
    monkeypatch.setattr(win32gui, "GetClassName", lambda h: {101: "Edit", 202: "RichEditD2DPT", 10: "SearchBox", 20: "NotepadTextBox"}[h])
    monkeypatch.setattr(win32gui, "IsWindowVisible", lambda h: True)
    monkeypatch.setattr(win32gui, "GetWindowRect", lambda h: {101: (100, 100, 260, 145), 202: (88, 173, 1512, 772)}[h])
    monkeypatch.setattr(win32gui, "GetParent", lambda h: {101: 10, 202: 20}[h])

    hwnd, rect = find_notepad_editor(999, timeout_s=0.2)
    assert hwnd == 202
    assert rect == (88, 173, 1512, 772)


def test_find_notepad_editor_waits_for_delayed_init(monkeypatch):
    import win32gui

    monkeypatch.setattr(win32gui, "IsWindow", lambda h: True)
    calls = {"n": 0}

    def _enum(hwnd, cb, _):
        calls["n"] += 1
        if calls["n"] >= 3:
            cb(303, None)

    monkeypatch.setattr(win32gui, "EnumChildWindows", _enum)
    monkeypatch.setattr(win32gui, "GetClassName", lambda h: {303: "RichEditD2DPT", 30: "NotepadTextBox"}[h])
    monkeypatch.setattr(win32gui, "IsWindowVisible", lambda h: True)
    monkeypatch.setattr(win32gui, "GetWindowRect", lambda h: (88, 173, 1200, 700))
    monkeypatch.setattr(win32gui, "GetParent", lambda h: 30)

    hwnd, _ = find_notepad_editor(999, timeout_s=1.0)
    assert hwnd == 303
    assert calls["n"] >= 3


def test_find_notepad_editor_times_out_cleanly(monkeypatch):
    import win32gui

    monkeypatch.setattr(win32gui, "IsWindow", lambda h: True)
    monkeypatch.setattr(win32gui, "EnumChildWindows", lambda h, cb, _: None)
    with pytest.raises(Refused, match="locate an active Notepad"):
        find_notepad_editor(999, timeout_s=0.1)


def test_ai_cursor_easing_and_coordinate_mapping():
    assert ease_in_out_cubic(0.0) == 0.0
    assert ease_in_out_cubic(0.5) == pytest.approx(0.5)
    assert ease_in_out_cubic(1.0) == 1.0
    assert ease_in_out_cubic(-1.0) == 0.0
    assert ease_in_out_cubic(2.0) == 1.0

    lx, ly, dpr = map_physical_to_logical(500, 300)
    assert dpr >= 1.0
    assert isinstance(lx, float) and isinstance(ly, float)


def test_aurora_glass_readability_opacity():
    from ui.preferences import Preferences, tokens

    p = Preferences()
    t = tokens(p, override=False)
    assert t["surface"].alphaF() >= 0.86
    assert t["surface"].lightness() < 35
