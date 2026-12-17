import json
from pathlib import Path
from threading import Event
from unittest.mock import patch
from urllib.request import Request, urlopen

import pytest

from config.settings import DEFAULT_PROMPT, Settings
from core.agent import Agent, Failure
from core.assistant import Assistant
from core.bridge import EditorBridge
from core.copilot import acquire_selection, detect_context_kind, format_diff_preview, is_sensitive_window
from core.events import Events, State as S
from core.memory import MemoryStore, is_sensitive_content
from providers.base import Provider
from providers.models import choose
from tools.coding import CodingCopilot, detect_language, parse_terminal_error, quick_static_diagnostics
from tools.registry import Refused
from tools.screen import ScreenContext
from tools.writing import SUPPORTED_LANGUAGES, WritingAssistant, local_quick_fix
from ui.markdown import compact_preview, extract_code_blocks, markdown_to_html
from ui.preferences import Preferences


def _settings():
    return Settings("qwen3:4b", "http://127.0.0.1:11434", 6, "default", False, DEFAULT_PROMPT)


class MockLLM(Provider):
    def __init__(self, reply="Corrected result."):
        self.reply = reply
        self.calls = []

    def stream(self, messages):
        self.calls.append(messages)
        yield self.reply


def test_events_allows_new_query_while_speaking():
    bus = Events()
    assert bus.move(S.ACTIVATING)
    assert bus.move(S.THINKING)
    assert bus.move(S.SUCCESS, "Answer 1")
    assert bus.move(S.SPEAKING, "Answer 1")
    # Submitting a second query while still speaking must transition cleanly!
    assert bus.move(S.THINKING, "Thinking…")


def test_copilot_qml_and_markdown_rendering():
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQuick import QQuickView

    app = QGuiApplication.instance() or QGuiApplication([])
    for name in ("Edges.qml", "Capsule.qml", "Orb.qml", "CopilotMenu.qml"):
        view = QQuickView()
        view.setSource(QUrl.fromLocalFile(str(Path("ui") / name)))
        assert not view.errors(), f"{name}: {view.errors()}"
        view.close()

    md = (
        "# Architecture\n\n"
        "Formula: $$\\text{Attention}(Q,K,V) = \\text{softmax}(\\frac{Q \\cdot K^T}{\\sqrt{d_k}}) V$$\n\n"
        "```python\ndef add(a, b):\n    return a + b\n```\n\n"
        "| Head | Dim |\n|---|---|\n| H1 | 64 |\n"
    )
    html = markdown_to_html(md, search="softmax")
    assert "background-color:#0d1320" in html
    assert "background-color:#265b6e" in html  # search highlight
    assert "√(d_k)" in html
    assert extract_code_blocks(md) == [("python", "def add(a, b):\n    return a + b")]
    assert compact_preview("### Self-Attention\n**Bold** `code`") == "Self-Attention\nBold code"


def test_copilot_privacy_exclusions_and_selection():
    assert is_sensitive_window("1password", "Vault")
    assert is_sensitive_window("chrome", "Sign in - Google Accounts (Incognito)")
    assert is_sensitive_window("powershell", "Enter password")
    assert not is_sensitive_window("Code", "assistant.py - Visual Studio Code")

    sensitive_ctx = ScreenContext(hwnd=1, app="chrome", title="InPrivate - Bank Login")
    with patch("core.copilot.foreground", return_value=sensitive_ctx):
        with pytest.raises(Refused, match="sensitive or private"):
            acquire_selection(1, Preferences())

    kind, lang = detect_context_kind("Code", "app.py - Visual Studio Code", "def foo(): pass")
    assert (kind, lang) == ("code", "python")
    tkind, _ = detect_context_kind("WindowsTerminal", "PowerShell", "Traceback (most recent call last):")
    assert tkind == "terminal"


def test_writing_assistant_spelling_grammar_cache_and_languages():
    assert SUPPORTED_LANGUAGES == ("English", "Hindi", "Malayalam")
    fixed = local_quick_fix("i would like to know weather you recieved my application")
    assert fixed == "I would like to know whether you received my application."

    wa = WritingAssistant()
    res = wa.suggest("i would like to know weather you recieved my application", action="fix_grammar")
    assert res.source == "local"
    assert res.suggested == "I would like to know whether you received my application."
    assert "- i would" in res.diff and "+ I would" in res.diff

    mock = MockLLM("Please find my updated application attached.")
    res2 = wa.suggest("fix this draft", action="rewrite_professional", provider=mock)
    assert res2.source == "ollama"
    assert len(mock.calls) == 1
    # Cached hit does not invoke provider again
    res3 = wa.suggest("fix this draft", action="rewrite_professional", provider=mock)
    assert res3.suggested == res2.suggested
    assert len(mock.calls) == 1

    # Disabled setting enforces permission boundary
    agent = Agent(_settings())
    agent.prefs = Preferences(writing_assist=False)
    out = agent.execute("Fix grammar: hello world", mock, lambda *_: None)
    assert isinstance(out, Failure)


def test_coding_copilot_terminal_and_safe_patching(tmp_path):
    assert detect_language("SELECT id, name FROM users;") == "sql"
    assert detect_language("Item { width: 100 }", "Card.qml") == "qml"
    assert any("syntax error" in d.lower() for d in quick_static_diagnostics("def broken(:\n    pass", "python"))
    assert any("shell=True" in d for d in quick_static_diagnostics("subprocess.run(cmd, shell=True)", "python"))

    tb = (
        "Traceback (most recent call last):\n"
        '  File "app.py", line 14, in <module>\n'
        "    import yaml\n"
        "ModuleNotFoundError: No module named 'yaml'"
    )
    term = parse_terminal_error(tb)
    assert term["kind"] == "python_traceback"
    assert "pip install yaml" in term["suggested_command"]
    assert term["requires_approval"] is True

    # Safe file modification requires approval and supports rollback
    src = tmp_path / "sample.py"
    src.write_text("def greet():\n    return 'hi'\n", encoding="utf-8")
    cc = CodingCopilot()
    patch_obj = cc.propose_file_edit(src, "def greet():\n    return 'hello'\n", workspace_root=tmp_path)
    assert "-    return 'hi'" in patch_obj.diff
    with pytest.raises(Refused, match="cancelled"):
        cc.apply_file_edit(patch_obj, ask=lambda *_: "deny")
    assert "'hi'" in src.read_text(encoding="utf-8")
    assert "Applied approved edit" in cc.apply_file_edit(patch_obj, ask=lambda *_: "once")
    assert "'hello'" in src.read_text(encoding="utf-8")
    assert "Rolled back" in cc.rollback_file_edit(patch_obj)
    assert "'hi'" in src.read_text(encoding="utf-8")

    # Outside workspace blocked
    with pytest.raises(Refused, match="outside"):
        cc.propose_file_edit(src, "x = 1", workspace_root=tmp_path / "other")


def test_memory_store_privacy_search_and_export(tmp_path):
    store = MemoryStore(tmp_path / "mem.sqlite3")
    with pytest.raises(Refused, match="Sensitive"):
        store.remember("note", "key", "sk-1234567890abcdefghijklmnop")
    assert is_sensitive_content("my password is secret")

    e = store.remember("project", "JARVIS Repo", r"Workspace is C:\collegeproject\jarvis")
    assert e.category == "project"
    hits = store.recall("collegeproject")
    assert len(hits) == 1 and hits[0].title == "JARVIS Repo"
    assert "JARVIS Repo" in store.export_markdown()
    assert json.loads(store.export_json())[0]["category"] == "project"
    assert store.forget_matching("JARVIS") == 1
    assert store.recall("") == []


def test_authenticated_editor_bridge_roundtrip(tmp_path):
    prefs = Preferences()
    bridge = EditorBridge(_settings(), lambda: prefs)
    port = bridge.start(port=0)
    try:
        # Unauthenticated request must fail with 401
        from urllib.error import HTTPError

        with pytest.raises(HTTPError) as err:
            urlopen(f"http://127.0.0.1:{port}/health", timeout=3)
        assert err.value.code == 401

        req = Request(
            f"http://127.0.0.1:{port}/assist",
            data=json.dumps(
                {
                    "mode": "writing",
                    "action": "fix_grammar",
                    "text": "i recieved teh file",
                }
            ).encode(),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {bridge.token}"},
            method="POST",
        )
        with urlopen(req, timeout=3) as resp:
            body = json.loads(resp.read().decode())
        assert body["suggested"] == "I received the file."
    finally:
        bridge.stop()


def test_operating_mode_aliases(tmp_path):
    rows = [
        {"model": "qwen3:4b", "usable": True, "score": 4, "capability": 4, "tps": 40, "latency": 0.2},
        {"model": "qwen3.5:9b", "usable": True, "score": 5, "capability": 6, "tps": 16, "latency": 0.7},
    ]
    bf = tmp_path / "bench.json"
    bf.write_text(json.dumps(rows), encoding="utf-8")
    with patch("providers.models.RESULTS", bf):
        assert choose(Preferences(profile="Deep"), "qwen3:4b", task="Explain") == "qwen3.5:9b"
        assert choose(Preferences(profile="Automatic"), "qwen3:4b", task="hi") == choose(
            Preferences(profile="Auto"), "qwen3:4b", task="hi"
        )
