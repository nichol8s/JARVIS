"""Live UI integration checks. Uses temporary preferences and synthetic SAPI audio."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ui import preferences
from ui.desktop import QApplication, Desktop, QTimer
from config.settings import load
from PySide6.QtWidgets import QListWidget, QComboBox
from providers.speech import Whisper, normalize, needs_review

app = QApplication([])
app.setQuitOnLastWindowClosed(False)
preferences.Preferences.read = classmethod(
    lambda cls: cls(hotkey="Ctrl+Shift+Space", wake=False, mute=True, command="Off")
)
d = Desktop(load())


def change():
    w = app.activeModalWidget()
    w.findChild(QListWidget).setCurrentRow(4)
    combo = next(c for c in w.findChildren(QComboBox) if c.findText("Nebula") >= 0)
    combo.setCurrentIndex(combo.findText("Nebula"))
    QTimer.singleShot(400, lambda: w.grab().save("data/preferences.png"))
    QTimer.singleShot(600, w.reject)


def synth(send, stop):
    import pythoncom
    from win32com.client import Dispatch

    pythoncom.CoInitialize()
    try:
        speaker = Dispatch("SAPI.SpVoice")
        stream = Dispatch("SAPI.SpMemoryStream")
        stream.Format.Type = 18
        speaker.AudioOutputStream = stream
        speaker.Speak(
            "Open Pokemon in YouTube"
            if "--variant" in sys.argv
            else "Open YouTube and search Pokemon",
            16,
        )
        send("transcribing", "Transcribing")
        text, score = Whisper().recognize(
            bytes(8000) + bytes(stream.GetData()) + bytes(32000)
        )
        print(text, score, flush=True)
        assert not needs_review(score, False)
        send("query", normalize(text))
    finally:
        pythoncom.CoUninitialize()


def start():
    QTimer.singleShot(500, change)
    d.configure()
    d.capture = synth
    d.activate()


def state(phase, text):
    print(phase, text, flush=True)
    if phase == "success":
        assert "Here are the YouTube results" in text
        QTimer.singleShot(600, lambda: d.cap.grabWindow().save("data/search.png"))
        QTimer.singleShot(1100, d.dismiss)
    elif phase == "dormant":
        QTimer.singleShot(50, app.quit)


d.bus.changed.connect(state)
QTimer.singleShot(200, start)
QTimer.singleShot(50000, lambda: app.exit(1))
sys.exit(app.exec())
