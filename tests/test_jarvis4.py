import json
from pathlib import Path
from threading import Event
from unittest.mock import MagicMock, patch

from PIL import Image
import pytest

from config.settings import DEFAULT_PROMPT, Settings
from core.agent import Agent, Failure
from core.assistant import Assistant, response_depth
from core.skills import interpret
from providers.base import Provider
from providers.models import choose, profiles
from providers.ollama import Ollama
from providers.tts import (
    ElevenLabsTTS,
    FallbackTTS,
    OpenAITTS,
    SapiTTS,
    create_tts,
    prepare_speech,
    provider_status,
)
from tools.artifacts import ArtifactEngine
from tools.filesystem import FileSystemController
from tools.local import SHELL_BLOCKLIST, discover_apps, launch
from tools.registry import Refused
from tools.screen import ScreenContext, ScreenContextManager, screen_plan
from tools.windows_actions import control_window
from ui.preferences import Preferences


def _settings():
    return Settings("qwen3:4b", "http://127.0.0.1:11434", 6, "default", False, DEFAULT_PROMPT)


class FakeProvider(Provider):
    def __init__(self, text="# Full Transformers Explanation\n\n" + ("Self-attention details. " * 40)):
        self.text = text
        self.calls = []

    def stream(self, messages):
        self.calls.append(messages)
        yield self.text


def test_response_depth_classification():
    assert response_depth("What is a transformer?") == "concise"
    assert response_depth("Explain transformers.") == "moderate"
    assert response_depth("Explain transformers in detail.") == "detailed"
    assert response_depth("Teach me transformers.") == "teaching"
    assert response_depth("Explain like I'm a beginner.") == "beginner"


def test_long_response_never_truncated_and_show_more():
    long_text = "## Attention\n\n" + ("Token relationships across parallel heads. " * 30)
    assistant = Assistant(_settings(), FakeProvider(long_text))
    chunks = list(assistant.reply("Explain Transformers in detail."))
    full = "".join(chunks)
    assert full == long_text
    assert assistant.last_answer == long_text
    assert assistant.agent.last_answer_text == long_text
    assert "".join(assistant.reply("Show more.")) == long_text


def test_screen_routing_contextual_pronouns_vs_concepts():
    assert screen_plan("What is this?") == [{"tool": "screen", "arguments": {"action": "describe"}}]
    assert screen_plan("Why is this happening?") == [{"tool": "screen", "arguments": {"action": "error"}}]
    assert screen_plan("What does this error mean?") == [{"tool": "screen", "arguments": {"action": "error"}}]
    assert screen_plan("Explain this.") == [{"tool": "screen", "arguments": {"action": "explain"}}]
    assert screen_plan("What is a transformer?") is None
    assert screen_plan("Explain this document") is None
    assert screen_plan("Close this tab") is None


def test_screen_manager_escalates_to_vision_when_uia_empty():
    mgr = ScreenContextManager()
    mgr.last_question = "What is this error?"
    prefs = Preferences(screen_enabled=True, accessibility=True, screenshots=True, retention=1)
    ctx = ScreenContext(hwnd=1234, app="Code", title="Visual Studio Code")
    img = Image.new("RGB", (64, 64), "black")
    with (
        patch("tools.screen.foreground", return_value=ctx),
        patch("tools.screen.accessible", return_value=ctx),
        patch("tools.screen.capture_active_window", return_value=img),
        patch("providers.models.describe", return_value="Visible Python Traceback on line 42") as desc_mock,
    ):
        out = mgr.execute("describe", prefs, None, Event())
    mgr.retain(None, 0)
    assert "Traceback" in out
    assert desc_mock.called


def test_screen_manager_escalates_to_vision_when_uia_raises():
    mgr = ScreenContextManager()
    mgr.last_question = "What is this?"
    prefs = Preferences(screen_enabled=True, accessibility=True, screenshots=True, retention=1)
    ctx = ScreenContext(hwnd=1234, app="App", title="Opaque Window")
    img = Image.new("RGB", (64, 64), "black")
    with (
        patch("tools.screen.foreground", return_value=ctx),
        patch("tools.screen.accessible", side_effect=Refused("Windows couldn't read that control.")),
        patch("tools.screen.capture_active_window", return_value=img),
        patch("providers.models.describe", return_value="Visible dialog text") as desc_mock,
    ):
        out = mgr.execute("describe", prefs, None, Event())
    mgr.retain(None, 0)
    assert "Visible dialog text" in out
    assert desc_mock.called


def test_filesystem_controller_folders_and_crud(tmp_path):
    desk = tmp_path / "Desktop"
    dl = tmp_path / "Downloads"
    desk.mkdir()
    dl.mkdir()
    old_pdf = dl / "old.pdf"
    new_pdf = dl / "transformer_paper.pdf"
    old_pdf.write_bytes(b"%PDF-1.4")
    new_pdf.write_bytes(b"%PDF-1.4")
    fs = FileSystemController(roots=[desk, dl])

    with patch("tools.filesystem.standard_folders", return_value={"desktop": desk, "downloads": dl}):
        assert fs.resolve_folder("Downloads") == dl
        with pytest.raises(Refused, match="Which folder"):
            fs.resolve_folder("folder")

        assert "Created folder AI Notes" in fs.create_folder("AI Notes", "Desktop")
        ai_notes = desk / "AI Notes"
        assert ai_notes.is_dir()
        assert fs.resolve_folder("Desktop/AI Notes") == ai_notes.resolve()

        found = fs.find_entries("transformer", ext="pdf", folder="Downloads")
        assert found == [new_pdf.resolve()]

        assert "Copied" in fs.copy(str(new_pdf), "AI Notes", ask=lambda _: "once")
        copied = ai_notes / "transformer_paper.pdf"
        assert copied.is_file()

        assert "Renamed" in fs.rename(str(copied), "study_notes.pdf")
        renamed = ai_notes / "study_notes.pdf"
        assert renamed.is_file()

        with pytest.raises(Refused):
            fs.delete(str(renamed), permanent=True, ask=lambda *_: "no")
        assert renamed.is_file()
        assert "Permanently deleted" in fs.delete(str(renamed), permanent=True, ask=lambda *_: "once")
        assert not renamed.exists()

        with pytest.raises(Refused):
            fs.create_folder("Bad", str(Path("C:/Windows/System32")))


def test_artifact_engine_all_formats_verified(tmp_path):
    from docx import Document
    from openpyxl import load_workbook
    from pptx import Presentation
    from pypdf import PdfReader

    eng = ArtifactEngine()
    md = (
        "# Transformer Architecture\n\n"
        "Self-attention connects all tokens in parallel.\n\n"
        "## Core Components\n\n"
        "- Scaled dot-product attention\n"
        "- Multi-head projections\n\n"
        "| Layer | Purpose |\n"
        "|---|---|\n"
        "| Encoder | Contextualize inputs |\n"
    )
    pdf = eng.create("pdf", "Transformers", md, folder=str(tmp_path))
    assert Path(pdf["path"]).is_file() and pdf["size"] > 0
    assert len(PdfReader(pdf["path"]).pages) >= 1

    docx = eng.create("docx", "Attention Notes", md, folder=str(tmp_path))
    assert Path(docx["path"]).is_file()
    assert len(Document(docx["path"]).paragraphs) >= 3

    xlsx_rows = json.dumps([["Name", "Score", "Status"], ["Alice", 95, "Pass"], ["Bob", 88, "Pass"]])
    xlsx = eng.create("xlsx", "Scores", xlsx_rows, folder=str(tmp_path))
    wb = load_workbook(xlsx["path"], read_only=True)
    ws = wb.active
    assert ws.cell(1, 1).value == "Name"
    assert ws.cell(2, 2).value == 95
    wb.close()

    pptx_md = "## Slide 1\n- Idea A\n- Idea B\n\n## Slide 2\n- Result X\n"
    pptx = eng.create("pptx", "Transformers Deck", pptx_md, folder=str(tmp_path))
    prs = Presentation(pptx["path"])
    assert len(prs.slides) == 3

    csv_meta = eng.create("csv", "Data", xlsx_rows, folder=str(tmp_path))
    assert "Alice,95,Pass" in Path(csv_meta["path"]).read_text(encoding="utf-8")

    with pytest.raises(Refused, match="overwrite"):
        eng.create("pdf", "Transformers", md, folder=str(tmp_path), ask=lambda _: "no")
    eng.create("pdf", "Transformers", md, folder=str(tmp_path), ask=lambda _: "once")


def test_app_discovery_and_tracked_window_control():
    apps = discover_apps()
    for blocked in ("powershell", "cmd", "pwsh"):
        assert blocked not in apps
    assert SHELL_BLOCKLIST.issuperset({"powershell", "cmd", "regedit"})
    assert launch("powershell") == "Unknown application."

    ctx = ScreenContext(hwnd=101, app="Blender", title="Blender")
    with (
        patch("tools.windows_actions.win32gui.IsWindow", return_value=True),
        patch("tools.windows_actions.foreground", return_value=ctx),
        patch("tools.windows_actions.win32gui.ShowWindow") as show_mock,
        patch("tools.windows_actions.win32gui.IsIconic", return_value=True),
    ):
        msg = control_window(101, "minimize", "Blender")
        assert "Minimized Blender" in msg
        show_mock.assert_called_once()


def test_clipboard_tools_respect_confirmation():
    agent = Agent(_settings())
    agent.prefs = Preferences(screen_enabled=True, automation=True, launch=True)
    agent.ask = lambda *_: "deny"
    res = agent.execute("Paste this into Notepad.", FakeProvider(), lambda *_: None)
    assert isinstance(res, Failure)
    assert "declined" in res.lower() or "denied" in res.lower()


def test_tts_prepare_speech_and_fallback(monkeypatch):
    raw = (
        "# Transformers\n\n"
        "See [paper](https://example.com/paper.pdf) & `code`.\n\n"
        "```python\nprint('hi')\n```\n\n"
        "- Parallel attention\n"
        "- Positional encoding\n"
    )
    spoken = prepare_speech(raw)
    assert "#" not in spoken
    assert "```" not in spoken
    assert "Code example omitted" in spoken
    assert "and" in spoken

    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    status = provider_status()
    assert status["Windows"].startswith("Available")
    assert "OPENAI_API_KEY" in status["OpenAI"]

    prefs = Preferences(tts_provider="Auto")
    tts = create_tts(prefs)
    assert isinstance(tts, FallbackTTS)
    assert tts.primary is None

    broken_primary = MagicMock()
    broken_primary.speak.side_effect = RuntimeError("network error")
    offline = MagicMock(spec=SapiTTS)
    fb = FallbackTTS(broken_primary, offline)
    fb.speak("Hello", lambda *_: None, Event())
    offline.speak.assert_called_once()

    with pytest.raises(RuntimeError):
        OpenAITTS(api_key="").speak("hi", lambda *_: None, Event())
    with pytest.raises(RuntimeError):
        ElevenLabsTTS(api_key="").speak("hi", lambda *_: None, Event())


def test_capabilities_summary_and_maximum_profile(tmp_path):
    agent = Agent(_settings())
    agent.prefs = Preferences(files=False, listen=False, speak_auto=False, profile="Maximum")
    summary = agent.capabilities_summary()
    assert "Disabled categories: files, voice" in summary
    rows = [
        {"model": "qwen3:4b", "usable": True, "score": 4, "capability": 4, "tps": 40, "latency": 0.2},
        {"model": "qwen3:8b", "usable": True, "score": 5, "capability": 5, "tps": 22, "latency": 0.4},
        {"model": "qwen3.5:9b", "usable": True, "score": 5, "capability": 6, "tps": 16, "latency": 0.7},
        {"model": "gpt-oss:20b", "usable": False, "score": 5, "capability": 7, "tps": 1, "latency": 20.0},
    ]
    ranked = profiles(rows)
    assert ranked["Fast"] == "qwen3:4b"
    assert ranked["Powerful"] == "qwen3.5:9b"
    bench_file = tmp_path / "bench.json"
    bench_file.write_text(json.dumps(rows), encoding="utf-8")
    with patch("providers.models.RESULTS", bench_file):
        assert choose(agent.prefs, "qwen3:4b", task="Plan a complex multi-app workflow") == "qwen3.5:9b"


def test_natural_commands_and_multistep_planner_with_replan(tmp_path):
    agent = Agent(_settings())
    assert interpret(agent, "Open Downloads.") == [{"tool": "fs_open_folder", "arguments": {"folder": "Downloads"}}]
    assert interpret(agent, "Make me a PDF explaining Transformers and save it to Desktop.") == [
        {
            "tool": "artifact_create",
            "arguments": {
                "format": "pdf",
                "title": "Transformers",
                "topic": "Transformers",
                "folder": "Desktop",
                "slides": 5,
            },
        }
    ]
    assert interpret(agent, "Create a 5-slide presentation about Transformers.")[0]["arguments"]["format"] == "pptx"

    desk = tmp_path / "Desktop"
    desk.mkdir()
    agent.fs = FileSystemController(roots=[desk])
    agent.prefs = Preferences(files=True, launch=True, agent=True, autonomy="Balanced", profile="Custom")
    agent.ask = lambda *_: "once"

    responses = iter(
        [
            json.dumps([{"tool": "fs_open_folder", "arguments": {"folder": "NonExistent"}}]),
            json.dumps([{"tool": "fs_create_folder", "arguments": {"name": "Transformer Study", "parent": "Desktop"}}]),
        ]
    )

    class MockOllama(Ollama):
        def stream(self, messages, **options):
            yield next(responses)

    with patch("tools.filesystem.standard_folders", return_value={"desktop": desk}):
        result = agent.execute(
            "Create a folder on Desktop called Transformer Study and open it.",
            MockOllama("http://127.0.0.1:11434", "qwen3:8b"),
            lambda *_: None,
        )
    assert "Created folder Transformer Study" in result
    assert (desk / "Transformer Study").is_dir()

    # Registry allows omitted optional defaults (slides=5) while rejecting omitted required args
    reg = agent.registry(Event(), FakeProvider())
    validated = reg.validate(
        [{"tool": "artifact_create", "arguments": {"format": "pdf", "title": "T", "topic": "T", "folder": "Desktop"}}],
        8,
        True,
    )
    assert validated[0]["arguments"]["slides"] == 5
    with pytest.raises(Refused):
        reg.validate([{"tool": "artifact_create", "arguments": {"format": "pdf"}}], 8, True)
