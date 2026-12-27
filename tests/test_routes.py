import json
from threading import Event, Thread
from unittest.mock import Mock

import pytest

from config.settings import DEEP_MODEL, FAST_MODEL, NORMAL_MODEL, load
from core.assistant import Assistant
from core.memory import MemoryStore
from core.router import parse
from providers.base import ProviderError
from providers.lifecycle import Lifecycle
from providers.models import ModelRouter
from providers.ollama import final_answer
from providers.speech_queue import SpeechQueue
from ui.preferences import Preferences


def test_command(monkeypatch):
    model = Mock()
    app = Assistant(load(), model)
    app.agent.desktop_agent.set_mode("ACTION")
    launch = Mock(return_value="Launched.")
    monkeypatch.setattr("tools.local.launch", launch)
    assert "".join(app.reply("Open the calculator.")) == "Launched."
    launch.assert_called_once()
    model.stream.assert_not_called()
    assert parse("Could you explain how to open calculator?") is None
    assert (
        parse("Open YouTube and search for Interstellar soundtrack.")[-1]["arguments"][
            "query"
        ]
        == "Interstellar soundtrack"
    )


@pytest.mark.parametrize(
    "text,model",
    [
        ("Fix the spelling of this sentence.", FAST_MODEL),
        ("Extract the date: Friday.", FAST_MODEL),
        ("Explain this Python function.", NORMAL_MODEL),
        ("Debug my async race", NORMAL_MODEL),
        ("Rewrite briefly: debug the code and explain", NORMAL_MODEL),
    ],
)
def test_routes(text, model):
    assert ModelRouter.route(Preferences(), NORMAL_MODEL, text).selected_model == model
    assert (
        ModelRouter.route(
            Preferences(profile="Custom", model="mine"), NORMAL_MODEL, text
        ).selected_model
        == "mine"
    )


class Api:
    def __init__(self):
        self.loaded = {NORMAL_MODEL}
        self.fail = False

    def info(self, path, body=None):
        if path == "/api/ps":
            return {"models": [{"name": n} for n in self.loaded]}
        if path == "/api/show":
            return {}
        if body["keep_alive"] == 0:
            self.loaded.discard(body["model"])
        else:
            assert not self.loaded
            self.loaded.add(body["model"])
            if self.fail and body["model"] == DEEP_MODEL:
                raise ProviderError("failed")
        return {"done": True}


@pytest.mark.parametrize("failure", [True, False])
def test_switch(monkeypatch, failure):
    monkeypatch.setattr("psutil.virtual_memory", lambda: Mock(available=13 * 2**30))
    engine = Lifecycle()
    monkeypatch.setattr("providers.lifecycle.engine", engine)
    api = Api()
    api.fail = failure
    prefs = Preferences(prewarm=True)
    phases = []
    with engine.lease(NORMAL_MODEL, lambda: False):
        assert engine.begin()
        worker = Thread(
            target=engine.switch, args=(api, prefs, NORMAL_MODEL, phases.append)
        )
        worker.start()
        assert engine.state == "INITIALIZING"
        with pytest.raises(ProviderError):
            with engine.lease(FAST_MODEL, lambda: False):
                pass
    worker.join(2)
    assert phases[:2] == ["UNLOADING", "WARMING"]
    if failure:
        assert engine.state == "ERROR"
    else:
        assert engine.state == "READY"
        assert api.loaded == {DEEP_MODEL}
        assert ModelRouter.route(prefs, NORMAL_MODEL, "hi").selected_model == DEEP_MODEL
        with engine.lease(FAST_MODEL, lambda: False) as lease:
            assert lease == (DEEP_MODEL, 8192)
        assert engine.begin()
        engine.switch(api, prefs, NORMAL_MODEL)
        assert engine.state == "OFF"
    assert api.loaded == {NORMAL_MODEL}
    assert not engine.owned


@pytest.mark.parametrize(
    "raw",
    [
        "Need answer",
        '{"final":"The user asks..."}',
        '{"final":"<think>x"}',
        '{"analysis":"secret","final":"ok"}',
    ],
)
def test_envelope(raw):
    with pytest.raises(ProviderError):
        final_answer(raw)
    text = "Think about this. " * 1000
    assert final_answer(json.dumps({"final": text})) == text


@pytest.mark.parametrize("mode,count", [("Never", 0), ("Always", 2), ("Adaptive", 1)])
def test_voice(mode, count):
    provider = Mock()
    q = SpeechQueue(Preferences(voice_mode=mode), Event(), lambda _: provider)
    q.feed("First. ")
    q.feed("Second.", final=True)
    q.close()
    assert provider.speak.call_count == count


def test_stale_speech():
    started, stop = Event(), Event()
    provider = Mock()
    provider.speak.side_effect = lambda *_: (started.set(), stop.wait(2))
    q = SpeechQueue(Preferences(voice_mode="Always"), stop, lambda _: provider)
    q.feed("First. Second. ")
    assert started.wait(1)
    stop.set()
    q.close()
    assert provider.speak.call_count == 1


def test_memory(tmp_path):
    assistant = Assistant(load(), Mock())
    store = assistant.agent.memory = MemoryStore(tmp_path / "notes.db")
    store.remember("note", "garden", "green " * 300)
    store.remember("note", "other", "the gardenia")
    prompt = assistant.context({"role": "user", "content": "the garden"})[0]["content"]
    assert "garden:" in prompt and "gardenia" not in prompt
    assert prompt.count("green") < 90


@pytest.mark.parametrize("free", [[3], [13, 0.1]])
def test_ram_guard(monkeypatch, free):
    readings = iter(free)
    monkeypatch.setattr(
        "psutil.virtual_memory", lambda: Mock(available=next(readings) * 2**30)
    )
    engine, api = Lifecycle(), Api()
    engine.begin()
    engine.switch(api, Preferences(), NORMAL_MODEL)
    assert engine.state == "ERROR"
    assert not api.loaded
    assert "RAM" in engine.error


def test_failed_generation_restores_normal(monkeypatch):
    monkeypatch.setattr("psutil.virtual_memory", lambda: Mock(available=13 * 2**30))
    engine, api = Lifecycle(), Api()
    engine.begin()
    engine.switch(api, Preferences(), NORMAL_MODEL)
    with pytest.raises(ProviderError), engine.lease(NORMAL_MODEL, lambda: False):
        raise ProviderError("lost stream")
    assert not api.loaded
    with engine.lease(NORMAL_MODEL, lambda: False) as (name, ctx):
        assert name == NORMAL_MODEL and ctx is None


def test_frame_cache(monkeypatch):
    from PIL import Image
    from tools.screen import ScreenContextManager

    screen = ScreenContextManager()
    model = Mock(return_value="description")
    monkeypatch.setattr("providers.models.describe", model)
    screen.image = Image.new("RGB", (2, 2))
    for _ in range(2):
        assert screen.analyze(None, "vision", screen.image, "what?") == "description"
    model.assert_called_once()
    screen.image.putpixel((0, 0), (12, 23, 34))
    screen.analyze(None, "vision", screen.image, "what?")
    assert model.call_count == 2
    screen.clear()
    assert screen.cached is None


def test_settings(tmp_path, monkeypatch):
    monkeypatch.setattr("ui.preferences.FILE", tmp_path / "preferences.json")
    prefs = Preferences(voice_mode="Always", overdrive_context=16384, telemetry=False)
    prefs.save()
    assert Preferences.read() == prefs


def test_concise_request():
    from providers.ollama import concise_request

    assert concise_request("Explain this in one sentence.")
    assert not concise_request("Explain how to debug this race in one sentence.")
    assert not concise_request("Explain this deeply.")


def test_tool_does_not_wait_for_speech(monkeypatch):
    from providers.speech_queue import SpeechQueue
    from ui.desktop import Desktop
    from core.events import Events, State

    started, launched = Event(), Event()
    synth = Mock()

    def speak(text, signal, stop):
        started.set()
        launched.wait(2)

    synth.speak.side_effect = speak
    monkeypatch.setattr(
        "ui.desktop.SpeechQueue",
        lambda prefs, stop: SpeechQueue(prefs, stop, lambda _: synth),
    )
    monkeypatch.setattr("win32gui.GetForegroundWindow", lambda: 0)
    desk = Mock()
    desk.settings = load()
    desk.backend = Assistant(desk.settings, Mock())
    desk.prefs = desk.backend.agent.prefs = Preferences()
    desk.backend.agent.desktop_agent.set_mode("ACTION")
    desk.bus = Events()
    desk.bus.move(State.ACTIVATING)
    events = []
    desk.worker.side_effect = lambda fn, *args, **kw: fn(
        lambda *event: events.append(event), Event()
    )

    def launch(name):
        assert started.wait(1)
        launched.set()
        return "Started calculator."

    monkeypatch.setattr("tools.local.launch", launch)
    Desktop.submit(desk, "Open calculator.")
    assert launched.is_set()
    assert (
        next(value for kind, value in events if kind == "completed")[0]
        == "Started calculator."
    )
    assert synth.speak.call_count == 1
