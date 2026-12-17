from unittest.mock import Mock

import pytest

from core.events import Events, State as S
from tools import local
from ui.voice import normalize


def test_events_and_cancel():
    bus = Events()
    states = []
    bus.changed.connect(lambda phase, detail: states.append(phase))
    assert not bus.move(S.SPEAKING)
    bus.move(S.ACTIVATING)
    ticket = bus.session
    bus.move(S.LISTENING)
    bus.move(S.TRANSCRIBING)
    bus.move(S.THINKING)
    bus.move(S.DEACTIVATING)
    assert ticket != bus.session
    assert not bus.move(S.SUCCESS)
    bus.move(S.DORMANT)
    assert states == [
        "activating",
        "listening",
        "transcribing",
        "thinking",
        "deactivating",
        "dormant",
    ]


@pytest.mark.parametrize(
    "query,expected",
    [
        ("what is my current cpu usage?", "48.5%"),
        ("How much RAM am I using?", "37%"),
        ("available RAM", "2.0 GiB"),
        ("And RAM?", "37%"),
        ("What's my battery percentage?", "No battery"),
        ("disk usage", "27%"),
        ("Show system status.", "CPU"),
    ],
)
def test_metrics(monkeypatch, query, expected):
    monkeypatch.setattr(local.psutil, "cpu_percent", lambda interval: 48.5)
    monkeypatch.setattr(
        local.psutil,
        "virtual_memory",
        lambda: Mock(percent=37, available=2**31, total=2**32),
    )
    monkeypatch.setattr(local.psutil, "sensors_battery", lambda: None)
    monkeypatch.setattr(
        local.psutil, "disk_usage", lambda drive: Mock(percent=27, free=2**30)
    )
    log = []
    assert expected in local.route(query, "default", log.append)
    assert log == ["Checking system status"]


def test_tool_event_order(monkeypatch):
    log = []
    monkeypatch.setattr(local, "launch", lambda name: log.append(name) or "done")
    assert local.route("open notepad", "default", log.append) == "done"
    assert log == ["Opening Notepad", "notepad"]
    assert "disabled" in local.route("open notepad", "default", log.append, False)
    assert len(log) == 2


def test_speech_names():
    assert normalize("jarvis open you tube") == "open youtube"
    assert normalize("open note pad") == "open notepad"


def test_speech_cpu():
    assert (
        normalize("what is my current cp you usage") == "what is my current cpu usage"
    )


def test_microphone_failure_releases_lock(monkeypatch):
    import sounddevice
    import vosk
    from threading import Event
    from ui import voice

    monkeypatch.setattr(voice, "model", Mock())
    monkeypatch.setattr(vosk, "KaldiRecognizer", Mock())
    monkeypatch.setattr(sounddevice, "RawInputStream", Mock(side_effect=OSError))
    with pytest.raises(OSError):
        voice.listen(Mock(), Event())
    assert not voice.MIC.locked()
