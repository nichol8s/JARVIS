"""Windows API probe. Only inspect a disposable test editor. Do not save images."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtWidgets import QApplication, QPlainTextEdit
from PySide6.QtCore import QTimer
from threading import Thread, Event
from tools.screen import ScreenContextManager, foreground
from ui.preferences import Preferences

app = QApplication([])
w = QPlainTextEdit()
w.setWindowTitle("Jarvis test document")
w.setPlainText("A test paragraph about the Moon.")
w.show()
w.activateWindow()
w.selectAll()
manager = ScreenContextManager()
manager.target = int(w.winId())
result = []


def run():
    from pywinauto import Desktop

    Desktop(backend="win32").window(handle=manager.target).set_focus()
    p = Preferences()
    assert foreground().hwnd == manager.target
    for action in ("identity", "read", "window"):
        value = manager.execute(action, p, None, Event())
        print(action, len(value), flush=True)
        result.append(value)
    assert manager.image.width > 0
    manager.clear()
    assert manager.image is None
    assert "Moon" in result[1]
    from tools.windows_actions import place_window

    for side in ("left", "right"):
        assert side in place_window(manager.target, side)
    result.append("passed")


QTimer.singleShot(700, lambda: Thread(target=run, daemon=True).start())
timer = QTimer()
timer.timeout.connect(lambda: app.quit() if "passed" in result else None)
timer.start(120)
QTimer.singleShot(8000, app.quit)
app.exec()
sys.exit(0 if "passed" in result else 1)
