from threading import Event
from unittest.mock import Mock
import json

import pytest

from config.settings import load
from core.agent import Agent
from core.router import parse
from providers.speech import normalize, needs_review
from ui import preferences
from tools.registry import Refused, step
from tools.documents import DocumentManager
from tools.mail import ContactResolver, Outlook
from tools.browser import BrowserManager


@pytest.fixture
def agent(tmp_path, monkeypatch):
    monkeypatch.setattr("core.agent.DB", tmp_path / "history.db")
    a = Agent(load(), preferences.Preferences())
    a.browser = Mock()
    a.browser.run.return_value = "observed"
    return a


@pytest.mark.parametrize(
    "source,expected",
    [
        ("open nod pad", "open notepad"),
        ("launch not pad", "launch notepad"),
        ("start notepadd", "start notepad"),
        ("I have a nod pad", "I have a nod pad"),
        ("open you tube and search Pokemon", "open youtube and search Pokemon"),
    ],
)
def test_normalization(source, expected):
    assert normalize(source) == expected


def test_review():
    assert needs_review(0.32, False) and needs_review(0.91, True)
    assert not needs_review(0.86, False)


@pytest.mark.parametrize(
    "q",
    [
        "Open YouTube and search Pokemon",
        "Search YouTube for Pokemon",
        "Can you open YouTube and look up Pokemon?",
        "Search Pokemon on YouTube",
        "Go to YouTube and search Pokemon",
        "I want to watch Pokemon",
        "Find Pokemon on YouTube",
    ],
)
def test_search(q):
    assert parse(q) == [step("youtube_open"), step("youtube_search", query="Pokemon")]


def test_play():
    assert parse(
        "Open YouTube, search for Interstellar soundtrack and play the first result."
    )[-1] == step("play_result", index=1)
    assert parse("Play the first one") == [step("play_result", index=1)]
    assert parse("Open Brave and search Google for RTX 3050 benchmarks") == [
        step("browser", name="brave"),
        step("web_search", query="RTX 3050 benchmarks"),
    ]


@pytest.mark.parametrize(
    "bad",
    [
        [],
        [step("unknown")],
        [step("media", action="eval")],
        [step("open_application", application="cmd")],
        [step("youtube_search", query=None)],
        [step("play_result", index=True)],
        [step("system", other=1)],
        [step("send_draft")],
        [step("youtube_open")] * 9,
    ],
)
def test_untrusted_plan(agent, bad):
    with pytest.raises(Refused):
        agent.registry(Event(), Mock()).validate(bad, 8, True)


def test_approval(agent):
    provider = Mock()
    provider.stream.return_value = [json.dumps([step("youtube_open")])]
    assert "denied" in agent.execute("navigate and visit youtube", provider, print)
    agent.browser.run.assert_not_called()
    agent.ask = lambda *args: "once"
    assert agent.execute("navigate and visit youtube", provider, print) == "observed"


def test_limits_and_cancel(agent):
    agent.prefs.steps = 1
    assert "limit" in agent.execute("Search YouTube for music", Mock(), print)
    agent.browser.run.assert_not_called()
    agent.prefs.steps = 8
    stop = Event()

    def cancel(*args):
        stop.set()
        return "opened"

    agent.browser.run.side_effect = cancel
    assert (
        agent.execute("Search YouTube for music", Mock(), print, stop) == "Cancelled."
    )
    assert agent.browser.run.call_count == 1


def test_results_match():
    b = BrowserManager("default")
    b.page = Mock(url="https://www.youtube.com/results?search_query=hi+there")
    assert b.is_results("hi there") and not b.is_results("other")
    b.page.url = "https://fake.example/results?search_query=hi+there"
    assert not b.is_results("hi there")
    b.close()


def test_migration(tmp_path, monkeypatch):
    f = tmp_path / "desktop.json"
    monkeypatch.setattr(preferences, "FILE", f)
    f.write_text('{"wake":true,"accent":"javascript:bad","browser":"brave"}')
    p = preferences.Preferences.read()
    assert p.wake and p.browser == "brave" and preferences.valid_color(p.accent)
    for c in ["#ae91ff", "#01d33e"]:
        p.accent = c
        p.save()
        assert preferences.Preferences.read().accent == c
        assert preferences.tokens(p)["accent"].name() == c


def test_document_scope(tmp_path):
    allowed = tmp_path / "approved"
    allowed.mkdir()
    d = DocumentManager([allowed])
    for name in ["resume1.txt", "resume2.txt"]:
        (allowed / name).write_text("First\nmachine learning")
    with pytest.raises(Refused, match="Which"):
        d.find("resume")
    with pytest.raises(Refused):
        d.approved(tmp_path / "outside.txt")
    assert "line 2" in d.answer(
        d.find("1"), "where does this document mention machine learning", None, Event()
    )


def test_mail(agent, monkeypatch, tmp_path):
    contacts = tmp_path / "contacts.json"
    contacts.write_text(
        json.dumps(
            [
                {"name": "Rahul A", "email": "a@example.org"},
                {"name": "Rahul B", "email": "b@example.org"},
            ]
        )
    )
    with pytest.raises(Refused, match="Which"):
        ContactResolver(contacts).resolve("Rahul")
    send = Mock(return_value="accepted")
    monkeypatch.setattr(Outlook, "send", send)
    assert "Local draft" in agent.execute(
        "Draft an email to a@example.org saying Hello", None, print
    )
    assert "not sent" in agent.execute("send draft", None, print)
    send.assert_not_called()
    agent.ask = lambda *args: "once"
    assert agent.execute("send draft", None, print) == "accepted"
    send.assert_called_once()


def test_attachment(agent, tmp_path, monkeypatch):
    agent.docs = DocumentManager([tmp_path])
    p = tmp_path / "resume.md"
    p.write_text("fictional")
    send = Mock()
    monkeypatch.setattr(Outlook, "send", send)
    agent.execute("Find my resume and email it to r@example.org", None, print)
    assert agent.draft.attachment == p
    send.assert_not_called()


def test_actual_formats(tmp_path):
    from docx import Document
    from openpyxl import Workbook

    manager = DocumentManager([tmp_path])
    word = Document()
    word.add_paragraph("test document")
    word.save(tmp_path / "word.docx")
    book = Workbook()
    book.active.append(["test document", 42])
    book.save(tmp_path / "sheet.xlsx")
    for name, value in {
        "notes.md": "test document",
        "test.py": "# test document",
        "list.csv": "test document,1",
        "record.json": '{"key":"test document"}',
    }.items():
        (tmp_path / name).write_text(value)
    for path in tmp_path.iterdir():
        assert "test document" in next(manager.sections(path))[1]


def test_session_scope(agent):
    agent.prefs.autonomy = "Low"
    agent.ask = Mock(return_value="session")
    agent.execute("Search YouTube for music", Mock(), print)
    agent.ask.assert_called_once()
    assert agent.session == {"automation"}
    agent.ask.return_value = "deny"
    assert "denied" in agent.execute("Check my latest emails", Mock(), print)


def test_no_microphone_data_on_silence():
    from providers.speech import capture

    stream = Mock()
    stream.read.return_value = (bytes(2560), False)
    assert capture(stream, Mock(), Event())[0] == b""


def test_speech_endpoint():
    from providers.speech import capture

    stream = Mock()
    stream.read.side_effect = [(b"\x10\x05" * 1280, False)] * 153 + [
        (bytes(2560), False)
    ] * 12
    pcm, clipped = capture(stream, Mock(), Event())
    assert len(pcm) > 320000 and not clipped


def test_partial(agent):
    agent.browser.run.side_effect = ["Opened YouTube.", Refused("Network error.")]
    assert (
        agent.execute("Open YouTube and search Pokemon", None, print)
        == "Opened YouTube. Network error."
    )


def test_confirmation_cannot_run_hidden_step(agent):
    provider = Mock()
    provider.stream.return_value = [
        json.dumps([step("youtube_open"), step("send_draft")])
    ]
    agent.execute("open youtube and then send", provider, print)
    agent.browser.run.assert_not_called()
