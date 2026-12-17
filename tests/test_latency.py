from unittest.mock import Mock
from threading import Event
import pytest

from config.settings import load
from core.assistant import Assistant
from core.skills import interpret
from providers.ollama import Ollama,routine_chat
from ui.preferences import Preferences


@pytest.mark.parametrize("query", [
    "Hello Jarvis!", "What day is it?", "What's my CPU usage and how much RAM is available?",
    "CPU and RAM", "Show CPU usage and RAM usage"
])
def test_local_shortcuts(query):
    provider=Mock()
    answer="".join(Assistant(load(),provider).reply(query))
    assert answer
    if "CPU" in query:
        assert "CPU" in answer and "available" in answer
    provider.stream.assert_not_called()


def test_safe_compound_routing(monkeypatch):
    assistant=Assistant(load(),Mock())
    assistant.agent.prefs=Preferences(launch=False)
    request="If Notepad is open, focus it; otherwise open it."
    assert "disabled" in "".join(assistant.reply(request))
    assert interpret(assistant.agent,"Find my resume and summarize it.")==[
        {"tool":"document","arguments":{"file":"my resume","question":"summary"}}]
    assert interpret(assistant.agent,request+" Also run commands.") is None


def test_focus_or_launch(monkeypatch):
    a=Assistant(load(),Mock())
    launch=Mock(return_value="started")
    focus=Mock(return_value="focused")
    monkeypatch.setattr("tools.local.launch",launch)
    monkeypatch.setattr("tools.computer.ComputerController.window",focus)
    registry=a.agent.registry(Event(),a.provider)
    for matches,result in [([1],"focused"),([],"started")]:
        monkeypatch.setattr("tools.computer.ScreenObserver.windows",Mock(return_value=matches))
        assert registry["focus_or_open"].handler("notepad")==result
    focus.assert_called_once_with("notepad","focus")
    launch.assert_called_once_with("notepad")


@pytest.mark.parametrize("query",["Explain this code","Prove it","What is 15 + 3?", "Explain why CPUs use caches","How should I design a database?","What is recursion? Think carefully."])
def test_reasoning_intact(query):
    assert not routine_chat(query)


def test_direct_eligibility():
    provider=Ollama("http://127.0.0.1:11434","qwen3:8b")
    messages=[{"role":"system","content":"Assistant"},{"role":"user","content":"Explain recursion in two sentences."}]
    def fake(*a,**kw):
        yield "Test"
    provider.stream=Mock(side_effect=fake)
    assert list(provider.chat_stream(messages))==["Test"]
    provider.stream.assert_called_once_with(messages,direct=True)
    previous=messages+[{"role":"assistant","content":"Test"},messages[-1]]
    assert list(provider.chat_stream(previous))==["Test"]
    provider.stream.assert_called_with(previous)
    provider.model="qwen3:4b"
    list(provider.chat_stream(messages))
    provider.stream.assert_called_with(messages)
