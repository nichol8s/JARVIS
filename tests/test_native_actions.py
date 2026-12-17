from types import SimpleNamespace

import pytest

from core.skills import interpret
from tools.calculator import operands
from tools.registry import Refused


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("Open Calculator and do 40 plus 50.", ["calculator"]),
        ("Take a screenshot and copy it.", ["screen", "screen"]),
        ("Open Downloads and find the newest PDF.", ["newest_pdf"]),
        ("Close this tab.", ["foreground_tab"]),
        ("Move this window to the left.", ["place_window"]),
        ("Open Notepad and write a summary of what's on my screen.", ["screen_note"]),
    ],
)
def test_desktop_requests(query, expected):
    assert [
        s["tool"] for s in interpret(SimpleNamespace(selected=None), query)
    ] == expected


def test_calculator_operands():
    assert operands("1.25 multiplied by 8") == ("1.25", "*", "8")
    for invalid in ["2 divided by 0", "1+2+3", "2+3 and close Calculator"]:
        with pytest.raises(Refused):
            operands(invalid)


def test_auto_vision_checks_memory_before_loading(monkeypatch):
    from unittest.mock import Mock
    from providers.models import ProviderManager, describe
    from providers.ollama import Ollama

    tags = {"models": [{"name": "vision", "size": 5 * 2**30}]}
    monkeypatch.setattr(
        ProviderManager,
        "info",
        lambda self, path: tags if path == "/api/tags" else {"models": []},
    )
    monkeypatch.setattr(
        "psutil.virtual_memory", lambda: SimpleNamespace(available=2**30)
    )
    image = Mock()
    with pytest.raises(Refused, match="memory"):
        describe(Ollama("http://127.0.0.1:11434", ""), "", image)
    image.copy.assert_not_called()
