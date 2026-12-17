"""Exercise voice-style activation, text, override and restored state without audio."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config.settings import load, ROOT
from ui.desktop import QApplication, Desktop, QTimer
from ui.preferences import Preferences

app = QApplication([])
app.setQuitOnLastWindowClosed(False)
Preferences.read = classmethod(
    lambda cls: cls(
        wake=False, listen=False, mute=True, command="Off", hotkey="Ctrl+Shift+Space"
    )
)
d = Desktop(load())
sequence = [
    ("CPU status", "aurora"),
    ("Override", "override"),
    ("CPU status", "quick"),
    ("Normal mode", "normal"),
]


def check():
    cmd, name = sequence.pop(0)
    active = d.panel.property("overdrive")
    print(name, active, d.panel.property("detail"), flush=True)
    if active != (name in ("override", "quick")):
        app.exit(2)
        return
    d.cap.grabWindow().save(str(ROOT / f"data/{name}.png"))
    if sequence:
        d.submit(sequence[0][0])
    else:
        d.dismiss()
        QTimer.singleShot(550, app.quit)


def changed(state, text):
    if state == "success":
        QTimer.singleShot(660, check)


d.bus.changed.connect(changed)
QTimer.singleShot(200, d.text)
QTimer.singleShot(800, lambda: d.submit(sequence[0][0]))
QTimer.singleShot(12000, lambda: app.exit(1))
sys.exit(app.exec())
