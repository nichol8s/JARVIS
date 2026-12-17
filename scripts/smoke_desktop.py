"""Explicit live test. Opens real apps only with --launch."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ui.desktop import QApplication, Desktop, QTimer
from config.settings import load
from PySide6.QtTest import QTest
from PySide6.QtCore import Qt
import ctypes

app = QApplication([])
app.setQuitOnLastWindowClosed(False)
d = Desktop(load())
d.prefs.listen = False
d.prefs.mute = True
queue = ["what is my current cpu usage?"]
if "--launch" in sys.argv:
    queue.extend(["open notepad", "open youtube"])


def type_query():
    d.cap.grabWindow().save("data/command.png")
    style = ctypes.windll.user32.GetWindowLongW(int(d.edge.winId()), -20)
    print("Edge WS_EX_TRANSPARENT:", bool(style & 0x20), flush=True)
    for char in queue.pop(0):
        QTest.keyClick(d.cap, char)
    QTest.keyClick(d.cap, Qt.Key_Return)


def changed(state, text):
    print(state, text, flush=True)
    if state == "ready":
        QTimer.singleShot(650, type_query)
    elif state == "success":
        QTimer.singleShot(400, lambda: d.cap.grabWindow().save("data/result.png"))
        QTimer.singleShot(550, d.dismiss)
    elif state == "dormant":
        if queue:
            QTimer.singleShot(100, d.text)
        else:
            app.exit(0)


d.bus.changed.connect(changed)


def post_hotkey():
    # Exercise the native filter without sending key strokes to other apps.
    ctypes.windll.user32.PostThreadMessageW(
        ctypes.windll.kernel32.GetCurrentThreadId(), 0x312, 83, 0
    )


QTimer.singleShot(200, post_hotkey)
QTimer.singleShot(14000, lambda: app.exit(1))
sys.exit(app.exec())
