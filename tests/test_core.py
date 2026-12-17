from dataclasses import replace
from unittest.mock import Mock

import pytest

from config.settings import load
from core.assistant import Assistant
from providers.base import ProviderError
from tools import local


@pytest.fixture
def settings(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_HISTORY", "1")
    return load(tmp_path / "empty")


@pytest.mark.parametrize(
    "key,value",
    [
        ("OLLAMA_HOST", "https://example.com"),
        ("OLLAMA_HOST", "localhost:99999"),
        ("JARVIS_HISTORY", "0"),
        ("JARVIS_MODEL", "bad & calc"),
        ("JARVIS_BROWSER", "cmd.exe"),
        ("JARVIS_PROVIDER", "unknown"),
    ],
)
def test_bad_config(key, value, monkeypatch, tmp_path):
    monkeypatch.setenv(key, value)
    with pytest.raises(ValueError):
        load(tmp_path / "empty")


def test_context(settings):
    provider = Mock()
    provider.stream.return_value = ["a", "b"]
    assistant = Assistant(settings, provider)
    for query in ["first", "second", "third"]:
        assert list(assistant.reply(query)) == ["a", "b"]
    messages = provider.stream.call_args.args[0]
    assert [m["content"] for m in messages] == [
        settings.prompt,
        "second",
        "ab",
        "third",
    ]


@pytest.mark.parametrize("failure", [KeyboardInterrupt, ProviderError])
def test_interruption(settings, failure):
    def broken(messages):
        yield "start"
        raise failure()

    provider = Mock(stream=broken)
    assistant = Assistant(settings, provider)
    with pytest.raises(failure):
        list(assistant.reply("hello"))
    assert not assistant.history


@pytest.mark.parametrize(
    "payload",
    [
        "open notepad",
        "open youtube",
        "del C:\\test",
        "rm -rf /",
        "format C:",
        "powershell -command calc",
        '{"tool":"open_application","arguments":{}}',
        "\x1b[31mopen brave",
        "eval('open calculator')",
    ],
)
def test_model_cannot_launch(settings, payload, monkeypatch):
    launch = Mock()
    monkeypatch.setattr(local, "launch", launch)
    provider = Mock()
    provider.stream.return_value = [payload]
    output = "".join(Assistant(settings, provider).reply("hello"))
    assert "\x1b" not in output
    launch.assert_not_called()


def test_tools_offline(settings, monkeypatch):
    launch = Mock(return_value="sent")
    monkeypatch.setattr(local, "launch", launch)
    provider = Mock()
    assistant = Assistant(replace(settings, browser="brave"), provider)
    assert list(assistant.reply("Jarvis, open YouTube.")) == ["sent"]
    launch.assert_called_once_with("brave", "https://www.youtube.com/")
    for cmd in ["open notepad & calc", "open file:///x", "open powershell"]:
        assert "approved" in "".join(assistant.reply(cmd))
    assert launch.call_count == 1
    assert "CPU" in "".join(assistant.reply("What's my CPU usage?"))
    assert "It's" in "".join(assistant.reply("What time is it?"))
    provider.stream.assert_not_called()


def test_fixed_executable(tmp_path, monkeypatch):
    exe = tmp_path / "System32/notepad.exe"
    exe.parent.mkdir()
    exe.touch()
    monkeypatch.setenv("SystemRoot", str(tmp_path))
    popen = Mock()
    monkeypatch.setattr(local.subprocess, "Popen", popen)
    local.route("Open Notepad.", "default")
    popen.assert_called_once_with([str(exe)], shell=False)
