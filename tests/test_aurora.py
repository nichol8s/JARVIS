from threading import Event
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit

import pytest

from config.settings import load
from core.assistant import Assistant
from core.override import Override
from core.router import parse
from providers.models import profiles
from tools import screen
from tools.browser import BrowserUnavailable, youtube_url
from tools.registry import Refused
from tools.screen import ScreenContext, ScreenContextManager
from ui import desktop
from ui.preferences import AURORA, Preferences, tokens


@pytest.mark.parametrize(
    "phrase",
    [
        "Open Pokemon in YouTube",
        "Open Pokemon on YouTube",
        "Search Pokemon on YouTube",
        "Search YouTube for Pokemon",
        "Find Pokemon videos",
        "Find Pokemon videos on YouTube",
        "Go to YouTube and search Pokemon",
        "Open YouTube and search for Pokemon",
        "Can you find Pokemon on YouTube?",
        "I want to watch Pokemon videos",
        "Look up Pokemon on YouTube",
        "Jarvis, open Planet Earth in You Tube.",
    ],
)
def test_semantic_search(phrase):
    plan = parse(phrase)
    assert plan[-1]["tool"] == "youtube_search"
    assert plan[-1]["arguments"]["query"] in (
        "Pokemon",
        "Pokemon videos",
        "Planet Earth",
    )


def test_url(monkeypatch):
    a = Assistant(load(), Mock())
    a.agent.browser = Mock()
    a.agent.browser.run.side_effect = BrowserUnavailable("offline")
    start = Mock()
    monkeypatch.setattr("tools.browser.os.startfile", start)
    assert "unverified" in "".join(a.reply("Open Earth & sky in YouTube"))
    start.assert_called_once_with(youtube_url("Earth & sky"))
    assert parse_qs(urlsplit(start.call_args.args[0]).query) == {
        "search_query": ["Earth & sky"]
    }


def test_context_permissions(monkeypatch):
    a = ScreenContextManager()
    p = Preferences(screen_enabled=False)
    spy = Mock()
    monkeypatch.setattr(screen, "foreground", spy)
    with pytest.raises(Refused):
        a.execute("describe", p, None, Event())
    spy.assert_not_called()
    p.screen_enabled = True
    p.clipboard_access = False
    with pytest.raises(Refused):
        a.execute("copy", p, None, Event())
    spy.assert_not_called()


def test_selection(monkeypatch):
    manager = ScreenContextManager()
    ctx = ScreenContext(43, "demo", "page", visible="other content")
    monkeypatch.setattr(screen, "foreground", lambda h: ctx)
    monkeypatch.setattr(screen, "accessible", lambda *a: None)
    sink = Mock()
    monkeypatch.setattr(screen, "write_clipboard", sink)
    with pytest.raises(Refused):
        manager.execute("copy", Preferences(), None, Event())
    sink.assert_not_called()
    ctx.selected = "specific selection"
    manager.execute("copy", Preferences(), None, Event())
    sink.assert_called_once_with(ctx.selected)


def test_active_window(monkeypatch):
    monkeypatch.setattr(screen.win32gui, "GetForegroundWindow", lambda: 12)
    monkeypatch.setattr(screen.win32gui, "IsWindow", lambda h: h == 12)
    monkeypatch.setattr(screen.win32gui, "GetWindowText", lambda h: "active page")
    monkeypatch.setattr(
        screen.win32process, "GetWindowThreadProcessId", lambda h: (1, 2)
    )
    proc = Mock()
    proc.name.return_value = "brave.exe"
    monkeypatch.setattr(screen.psutil, "Process", lambda pid: proc)
    assert screen.foreground().app == "brave"


def test_capture_expiry(monkeypatch):
    manager = ScreenContextManager()
    monkeypatch.setattr(
        screen, "foreground", lambda h: ScreenContext(43, "demo", "page")
    )
    monkeypatch.setattr(screen, "capture_screen", lambda h: "image")
    manager.execute("capture", Preferences(retention=1), None, Event())
    assert manager.image == "image"
    manager.timer.function()
    assert manager.image is None
    manager.clear()


def test_ambient_flags(monkeypatch):
    gui = desktop.win32gui
    setter = Mock()
    monkeypatch.setattr(gui, "GetWindowLong", lambda *a: 0)
    monkeypatch.setattr(gui, "SetWindowLong", setter)
    win = Mock()
    win.winId.return_value = 4
    desktop.passive(win, True)
    assert setter.call_args.args[-1] & 0x08000020 == 0x08000020
    desktop.passive(win)
    assert not setter.call_args.args[-1] & 0x20
    win.requestActivate.assert_not_called()
    desktop.focus_text(win)
    win.requestActivate.assert_called_once()


def test_override_time_and_policy():
    clock = Mock(return_value=25)
    mode = Override(clock)
    assert mode.command("Jarvis override", 5) == "Ready."
    assert mode.active and "short" in mode.prompt("text")
    clock.return_value = 326
    assert not mode.active and mode.prompt("text") == "text"
    mode.command("override", -1)
    mode.finish()
    assert not mode.active


def test_override_respects_denials(monkeypatch):
    a = Assistant(load(), Mock())
    a.agent.prefs = Preferences(launch=False, observe=False)
    assert list(a.reply("/override")) == ["Ready."]
    assert "disabled" in "".join(a.reply("Open Notepad"))
    assert "disabled" in "".join(a.reply("Take a screenshot"))
    a.agent.prefs.launch = True
    a.agent.prefs.autonomy = "Low"
    a.agent.ask = Mock(return_value="deny")
    assert "denied" in "".join(a.reply("Open Notepad"))
    a.agent.ask.assert_called_once()
    assert list(a.reply("Stand down.")) == ["Normal mode."]


def test_restore_theme(tmp_path, monkeypatch):
    monkeypatch.setattr("ui.preferences.FILE", tmp_path / "config.json")
    p = Preferences(aurora="Nebula")
    p.accent, p.secondary, p.halo = AURORA["Nebula"]
    p.save()
    restored = Preferences.read()
    assert tokens(restored, True)["accent"].name() == p.override_color
    assert tokens(restored)["accent"].name() == AURORA["Nebula"][0]
    assert restored.aurora == "Nebula"


def test_profiles():
    rows = [
        dict(model="quick", score=4, tps=20, latency=1),
        dict(model="slow", score=5, tps=8, latency=6),
    ]
    assert profiles(rows) == {"Fast": "quick", "Balanced": "quick", "Powerful": "slow"}
    assert profiles([dict(model="poor", score=2, tps=90, latency=1)]) == {}


def test_screen_delegation_disabled_in_override():
    a = Assistant(load(), Mock())
    a.agent.prefs = Preferences(screen_enabled=False)
    list(a.reply("enable override"))
    assert "disabled" in "".join(a.reply("Watch Codex"))
    assert "disabled" in "".join(a.reply("Copy this"))


def test_save_selection(monkeypatch, tmp_path):
    from pathlib import Path

    (tmp_path / "Downloads").mkdir()
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(
        screen, "foreground", lambda h: ScreenContext(10, "test", "app", "Hello")
    )
    monkeypatch.setattr(screen, "accessible", lambda *a: None)
    manager = ScreenContextManager()
    manager.execute("save_selection", Preferences(), None, Event())
    assert next((tmp_path / "Downloads").glob("*.txt")).read_text() == "Hello"


def test_vision_requires_capability(monkeypatch):
    from providers.models import Capabilities, ProviderManager, describe

    monkeypatch.setattr(
        ProviderManager,
        "capabilities",
        lambda *_: Capabilities(True, True, False, True),
    )
    with pytest.raises(Refused, match="vision"):
        describe(Mock(host="http://127.0.0.1:11434"), "unavailable", Mock())


def test_no_clipboard_fallback(monkeypatch):
    a = Assistant(load(), Mock())
    a.agent.prefs = Preferences()
    a.agent.ask = Mock(return_value="deny")
    clipboard = Mock()
    monkeypatch.setattr(screen.clip, "OpenClipboard", clipboard)
    assert "declined" in "".join(a.reply("read clipboard"))
    clipboard.assert_not_called()


def test_override_prefix_and_glass_materials():
    a = Assistant(load(), Mock())
    assert list(a.reply("Jarvis, override")) == ["Ready."]
    out = "".join(a.reply("Jarvis, CPU status?"))
    assert out.startswith("CPU ") and "RAM " in out
    aurora = tokens(Preferences(theme="Aurora Glass"))["surface"]
    liquid = tokens(Preferences(theme="Liquid Glass"))["surface"]
    smoked = tokens(Preferences(theme="Smoked Glass"))["surface"]
    assert liquid.alphaF() < aurora.alphaF() < smoked.alphaF()


def test_agent_model_uses_context_size(monkeypatch):
    from providers.ollama import Ollama

    captured = {}

    def fake_stream(self, messages, *, schema):
        assert "system" in schema["items"]["properties"]["tool"]["enum"]
        captured["model"] = self.model
        captured["ctx"] = self.context_size
        yield '[{"tool": "system", "arguments": {}}]'

    monkeypatch.setattr(Ollama, "stream", fake_stream)
    a = Assistant(load(), Mock())
    a.agent.prefs = Preferences(agent_model="qwen3:8b", context_size=8192)
    a.agent.ask = Mock(return_value="once")
    result = a.agent.execute("Open settings and then check status", a.provider, lambda _: None)
    assert result
    assert captured == {"model": "qwen3:8b", "ctx": 8192}


def test_restore_focus_and_passive_clears_transparent(monkeypatch):
    gui = desktop.win32gui
    monkeypatch.setattr(gui, "GetWindowLong", lambda *a: 0x080000A8)
    setter = Mock()
    monkeypatch.setattr(gui, "SetWindowLong", setter)
    win = Mock()
    win.winId.return_value = 4
    desktop.passive(win, False)
    assert not (setter.call_args.args[-1] & 0x20)
    fg = Mock()
    monkeypatch.setattr(gui, "IsWindow", lambda h: h == 99)
    monkeypatch.setattr(gui, "SetForegroundWindow", fg)
    desktop.restore_focus(99, {4, 5})
    fg.assert_called_once_with(99)
    desktop.restore_focus(4, {4, 5})
    fg.assert_called_once()


def test_companion_views_alpha_and_no_errors():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    assert app is not None
    for name in ("Edges", "Capsule", "Orb"):
        v = desktop.view(name)
        assert v.format().alphaBufferSize() == 8
        assert v.errors() == []
        v.close()


@pytest.mark.parametrize(
    "payload",
    [
        "not json at all",
        '{"tool": "system", "arguments": {}}',
        "[]",
        '[{"tool": "unknown_tool", "arguments": {}}]',
        '[{"tool": "open_application", "arguments": {}}]',
        '[{"tool": "open_application", "arguments": {"application": "cmd.exe"}}]',
        '[{"tool": "system", "arguments": {"shell": "whoami"}}]',
    ],
)
def test_planner_rejects_malformed_or_invalid_actions(monkeypatch, payload):
    from providers.ollama import Ollama
    from tools import local

    launch_spy = Mock()
    monkeypatch.setattr(local, "launch", launch_spy)
    monkeypatch.setattr(Ollama, "stream", lambda *a, **kw: iter([payload]))
    a = Assistant(load(), Ollama("http://127.0.0.1:11434", "qwen3:8b"))
    a.agent.prefs = Preferences()
    a.agent.ask = Mock(return_value="once")
    out = "".join(a.reply("Check system status and open something"))
    assert out
    launch_spy.assert_not_called()


def test_planner_permission_denial_blocks_execution(monkeypatch):
    from providers.ollama import Ollama
    from tools import local

    launch_spy = Mock()
    monkeypatch.setattr(local, "launch", launch_spy)
    monkeypatch.setattr(
        Ollama,
        "stream",
        lambda *a, **kw: iter(['[{"tool": "open_application", "arguments": {"application": "notepad"}}]']),
    )
    a = Assistant(load(), Ollama("http://127.0.0.1:11434", "qwen3:8b"))
    a.agent.prefs = Preferences()
    a.agent.ask = Mock(return_value="deny")
    out = "".join(a.reply("Check system and open notepad"))
    assert "denied" in out.lower()
    a.agent.ask.assert_called_once()
    launch_spy.assert_not_called()


def test_auto_profile_routing_and_keep_alive(monkeypatch):
    from types import SimpleNamespace
    from providers.models import choose

    monkeypatch.setattr("psutil.virtual_memory", lambda: SimpleNamespace(available=8 * 2**30))
    prefs = Preferences(profile="Auto")
    assert choose(prefs, "qwen3.5:9b", task="Explain recursion") == "qwen3.5:9b"
    assert choose(prefs, "qwen3.5:9b", task="Plan a multi-step workflow") == "qwen3.5:9b"
    assert choose(prefs, "qwen3:4b", fast=True) == "qwen3:4b"
    monkeypatch.setattr("psutil.virtual_memory", lambda: SimpleNamespace(available=2 * 2**30))
    assert choose(prefs, "qwen3.5:9b", task="Plan a multi-step workflow") == "qwen3.5:9b"
    prefs.powerful_model = "custom-power"
    monkeypatch.setattr("psutil.virtual_memory", lambda: SimpleNamespace(available=8 * 2**30))
    assert choose(prefs, "qwen3:4b", task="Plan a workflow") == "custom-power"


