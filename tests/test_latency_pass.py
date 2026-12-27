"""Local integration checks without user files, real actions, or a running server."""

import json
from io import BytesIO
from threading import Event
from unittest.mock import Mock

import pytest
from pypdf import PdfReader

from config.settings import FAST_MODEL, NORMAL_MODEL, VISION_MODEL, load
from core.agent import Failure
from core.assistant import Assistant
from core.metrics import trace
from core.skills import interpret
from providers.models import ModelRouter
from providers.ollama import Ollama
from ui.preferences import Preferences

REQUEST = "Explain transformer neural networks in detail, approximately 1,000 words, and create a PDF containing the complete explanation. Save it to my Desktop and show me the file."


@pytest.fixture
def app(monkeypatch, tmp_path):
    assistant = Assistant(load(), Mock())
    assistant.agent.prefs = Preferences(memory_enabled=False)
    monkeypatch.setattr(assistant.agent.fs, "resolve_folder", lambda *_: tmp_path)
    assistant.provider.stream.return_value = iter(
        ["Transformers use attention. ", "Each token has an embedding."]
    )
    return assistant


def test_combined_once(app, tmp_path):
    with trace() as row:
        chunks = list(app.reply(REQUEST))
    assert chunks[0].startswith("Transformers")
    assert app.provider.stream.call_count == 1
    assert row["tools"][0]["tool"] == "answer_artifact"
    assert "artifact_verification_ms" in row
    path = next(tmp_path.glob("*.pdf"))
    assert str(path) in chunks[-1]
    assert "Each token" in PdfReader(path).pages[0].extract_text()
    for prompt in ["Save this answer as a PDF.", "Export the previous answer to PDF."]:
        assert "Created" in "".join(app.reply(prompt))
    assert len(list(tmp_path.glob("*.pdf"))) == 3
    assert app.provider.stream.call_count == 1


def test_denied_export(app, tmp_path):
    app.agent.prefs.files = False
    assert isinstance(next(app.reply(REQUEST)), Failure)
    assert not list(tmp_path.iterdir())
    app.provider.stream.assert_not_called()


def test_cancel_before_render(app, tmp_path):
    stop = Event()
    parts = app.reply(REQUEST, stop=stop)
    assert next(parts)
    stop.set()
    list(parts)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    "command,tool",
    [
        ("Increase volume", "system_volume"),
        ("Mute audio", "system_mute"),
        ("Unmute system sound", "system_mute"),
    ],
)
def test_system_commands(app, command, tool):
    assert interpret(app.agent, command)[0]["tool"] == tool
    app.agent.prefs.automation = False
    assert "disabled" in "".join(app.reply(command)).lower()
    app.provider.stream.assert_not_called()


@pytest.mark.parametrize("model", [NORMAL_MODEL, VISION_MODEL])
@pytest.mark.parametrize(
    "question,expected",
    [
        ("Explain transformers in detail", False),
        ("Prove the theorem", True),
        ("Debug the race condition", True),
    ],
)
def test_thinking(model, question, expected, monkeypatch):
    conn = Mock()
    response = BytesIO(
        b'{"message":{"thinking":"private","content":""}}\n{"message":{"content":"answer"},"done":true}\n'
    )
    response.status = 200
    conn.getresponse.return_value = response
    monkeypatch.setattr("providers.ollama.HTTPConnection", Mock(return_value=conn))
    assert list(
        Ollama(load().host, model).stream([{"role": "user", "content": question}])
    ) == ["answer"]
    assert json.loads(conn.request.call_args.args[2])["think"] is expected


def test_resident_and_followup():
    prefs = Preferences()
    assert (
        ModelRouter.route(
            prefs, NORMAL_MODEL, "Explain RAM in two sentences"
        ).selected_model
        == FAST_MODEL
    )
    assert (
        ModelRouter.route(
            prefs, NORMAL_MODEL, "Explain RAM in two sentences", resident=[NORMAL_MODEL]
        ).selected_model
        == NORMAL_MODEL
    )
    assert (
        ModelRouter.route(
            prefs, NORMAL_MODEL, "Explain it in two sentences", history=True
        ).selected_model
        == NORMAL_MODEL
    )
    assert (
        ModelRouter.route(
            prefs, NORMAL_MODEL, "What does Python x[::-1] do?"
        ).selected_model
        == NORMAL_MODEL
    )
    assert (
        ModelRouter.route(
            prefs, NORMAL_MODEL, "Explain RAM in two sentences", tools=True
        ).selected_model
        == NORMAL_MODEL
    )


def test_unique_ids():
    with trace() as first, trace() as second:
        assert first["request_id"] != second["request_id"]


def test_rejected_artifact_does_not_replace_existing_file(app, tmp_path, monkeypatch):
    from tools.registry import Refused

    target = tmp_path / "Report.pdf"
    target.write_bytes(b"original")
    monkeypatch.setattr(
        app.agent.artifacts, "verify", Mock(side_effect=Refused("invalid"))
    )
    with pytest.raises(Refused, match="invalid"):
        app.agent.artifacts.create(
            "pdf",
            "Report",
            "Real content.",
            folder=str(tmp_path),
            ask=lambda *_: "once",
        )
    assert target.read_bytes() == b"original"
    assert list(tmp_path.iterdir()) == [target]


def test_failed_pdf_preserves_answer(app, monkeypatch):
    monkeypatch.setattr(
        app.agent.artifacts, "create", Mock(side_effect=PermissionError())
    )
    answer = "".join(app.reply(REQUEST))
    assert "Transformers use attention." in answer and "PDF export failed" in answer
    assert app.agent.last_artifact is None
    assert app.last_answer.endswith("embedding.")


def test_do_not_evict_unrelated_model():
    from providers.base import ProviderError
    from providers.lifecycle import Lifecycle

    api = Mock()
    with pytest.raises(ProviderError):
        Lifecycle().release_previous(
            api, NORMAL_MODEL, [{"name": "external", "size": 8 * 2**30}]
        )
    api.info.assert_not_called()
