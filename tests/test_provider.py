from io import BytesIO
from unittest.mock import Mock

import pytest

from providers.base import ProviderError
from providers.ollama import Ollama


@pytest.fixture
def api(monkeypatch):
    def make(body, status=200):
        response = BytesIO(body)
        response.status = status
        connection = Mock()
        connection.getresponse.return_value = response
        monkeypatch.setattr(
            "providers.ollama.HTTPConnection", Mock(return_value=connection)
        )
        return Ollama("http://127.0.0.1:11434", "qwen3:4b")

    return make


def test_stream(api):
    provider = api(
        b'{"message":{"thinking":"hidden","content":""}}\n'
        b'{"message":{"content":"Hi"}}\n'
        b'{"message":{"content":"!"},"done":true}\n'
    )
    assert list(provider.stream([])) == ["Hi", "!"]


@pytest.mark.parametrize(
    "body",
    [
        b"garbage",
        b'{"message":{"content":"partial"}}',
        b'{"message":{"content":7}}',
        b'{"error":"secret"}',
    ],
)
def test_bad_stream(api, body):
    with pytest.raises(ProviderError) as error:
        list(api(body).stream([]))
    assert "secret" not in str(error.value)


def test_models(api):
    api(b'{"models":[{"name":"qwen3:4b"}]}').health_check()
    with pytest.raises(ProviderError, match="ollama pull"):
        api(b'{"models":[]}').health_check()


def test_offline(monkeypatch):
    monkeypatch.setattr(
        "providers.ollama.HTTPConnection.request",
        Mock(side_effect=ConnectionRefusedError),
    )
    with pytest.raises(ProviderError, match="ollama serve"):
        Ollama("http://127.0.0.1:11434", "qwen3:4b").health_check()


def test_cancel_during_hidden_thinking(api):
    provider = api(
        b'{"message":{"thinking":"hidden","content":""}}\n'
        b'{"message":{"content":"late"},"done":true}\n'
    )
    provider.cancelled = lambda: True
    assert list(provider.stream([])) == []


def test_qwen_generation_budget(monkeypatch):
    import json

    connection = Mock()
    response = BytesIO(b'{"message":{"content":"short"},"done":true}\n')
    response.status = 200
    connection.getresponse.return_value = response
    monkeypatch.setattr(
        "providers.ollama.HTTPConnection", Mock(return_value=connection)
    )
    provider = Ollama("http://127.0.0.1:11434", "qwen3:4b")
    messages = [{"role": "system", "content": "Be concise."}]
    assert list(provider.stream(messages)) == ["short"]
    body = json.loads(connection.request.call_args.args[2])
    assert body["think"] is True
    assert body["options"]["num_predict"] > 1024
    assert messages[0]["content"] == "Be concise."
