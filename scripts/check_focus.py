"""Windows integration probe. Only targets our own disposable editor."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import win32gui, win32con
from PySide6.QtWidgets import QPlainTextEdit
from PySide6.QtCore import QTimer
from ui.desktop import QApplication, Desktop
from ui.preferences import Preferences
from config.settings import load

app = QApplication([])
app.setQuitOnLastWindowClosed(False)
Preferences.read = classmethod(
    lambda cls: cls(
        wake=False, listen=False, mute=True, command="Off", hotkey="Ctrl+Shift+Space"
    )
)
d = Desktop(load())
editor = QPlainTextEdit()
editor.setWindowTitle("Jarvis focus test")
editor.resize(500, 300)
editor.show()
editor.activateWindow()
editor.setFocus()
target = int(editor.winId())
point = win32gui.ClientToScreen(target, (90, 80))


def begin():
    from pywinauto import Desktop as NativeDesktop

    NativeDesktop(backend="win32").window(handle=target).set_focus()
    print("initial editor focus", win32gui.GetForegroundWindow() == target, flush=True)
    d.activate()
    QTimer.singleShot(800, probe)


def probe():
    actual = win32gui.WindowFromPoint(point)
    focused = win32gui.GetForegroundWindow() == target
    through = actual == target or win32gui.IsChild(target, actual)
    print("voice retained focus", focused, "hit through", through, flush=True)
    print(
        "edge style",
        hex(win32gui.GetWindowLong(int(d.edge.winId()), win32con.GWL_EXSTYLE)),
    )
    if not (focused and through):
        app.exit(2)
        return
    d.text()
    QTimer.singleShot(300, finish)


def finish():
    ok = win32gui.GetForegroundWindow() == int(d.cap.winId())
    print("explicit text focus", ok)
    d.dismiss()
    QTimer.singleShot(550, lambda: app.exit(0 if ok else 3))


QTimer.singleShot(500, begin)
QTimer.singleShot(7000, lambda: app.exit(4))
sys.exit(app.exec())
