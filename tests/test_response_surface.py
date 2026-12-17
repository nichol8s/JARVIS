from pathlib import Path
from PySide6.QtGui import QGuiApplication
from PySide6.QtQuick import QQuickView
from PySide6.QtCore import QUrl


def test_full_response_and_more_survive_speech():
    app = QGuiApplication.instance() or QGuiApplication([])
    view = QQuickView()
    view.setSource(QUrl.fromLocalFile(str(Path("ui/Capsule.qml").resolve())))
    assert not view.errors()
    root = view.rootObject()
    text = "Transformers use attention to relate tokens. " * 50
    root.setProperty("fullText", text)
    root.setProperty("detail", text)
    for phase in ("success", "speaking"):
        root.setProperty("phase", phase)
        app.processEvents()
        assert root.property("isLongResponse")
        assert root.property("effectiveFullText") == text
    root.setProperty("expanded", True)
    assert root.property("effectiveFullText") == text
    view.close()


def test_read_full_answer_is_not_summarized():
    from providers.tts import prepare_speech
    text = "Attention relates words. " * 40
    assert len(prepare_speech(text, summaries_only=False)) > 360
    assert len(prepare_speech(text, summaries_only=True)) < 360


def test_requested_word_count_selects_detailed():
    from core.assistant import response_depth
    assert response_depth("Explain Transformers in approximately 1000 words.") == "detailed"
    assert response_depth("Explain recursion in two sentences.") == "concise"
