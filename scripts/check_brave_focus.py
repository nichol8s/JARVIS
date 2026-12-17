"""Check real Windows hit testing over Brave without moving the user's mouse."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import win32gui
from playwright.sync_api import sync_playwright
from ui.desktop import QApplication, Desktop, QTimer
from ui.preferences import Preferences
from config.settings import load
from tools.browser import executable
from tools.screen import foreground

app = QApplication([])
app.setQuitOnLastWindowClosed(False)
Preferences.read = classmethod(
    lambda cls: cls(wake=False, listen=False, command="Off", hotkey="Ctrl+Shift+Space")
)
desktop = Desktop(load())
with sync_playwright() as pw:
    browser = pw.chromium.launch(headless=False, executable_path=executable("brave"))
    ctx = browser.new_context()
    a = ctx.new_page()
    a.set_content("<title>Jarvis disposable tab A</title>")
    b = ctx.new_page()
    b.set_content(
        "<title>Jarvis disposable tab B</title><input autofocus><div style='height:4000px'></div>"
    )
    b.bring_to_front()
    b.wait_for_timeout(300)
    from pywinauto import Desktop as NativeDesktop
    from tools.computer import ScreenObserver

    targets = [h for h in ScreenObserver().windows("brave") if "Jarvis disposable tab B" in foreground(h).title]
    assert len(targets) == 1
    NativeDesktop(backend="win32").window(handle=targets[0]).set_focus()
    active = foreground()
    assert active.app.lower() == "brave" and "Jarvis disposable" in active.title
    rect = win32gui.GetWindowRect(active.hwnd)
    points = [(rect[0] + 250, rect[1] + 22), (rect[0] + 210, rect[1] + 210)]
    original = [win32gui.WindowFromPoint(p) for p in points]
    desktop.activate()

    def verify():
        try:
            assert foreground().hwnd == active.hwnd
            assert [win32gui.WindowFromPoint(p) for p in points] == original
            print(
                "Windows hit targets unchanged on tab strip and page; keyboard focus retained."
            )
            a.bring_to_front()
            b.bring_to_front()
            b.keyboard.type("test input")
            b.mouse.wheel(0, 500)
            b.wait_for_function("scrollY > 0", timeout=2500)
            assert b.locator("input").input_value() == "test input"
            print("Tab switching, scrolling and typing passed via Playwright.")
            desktop.dismiss()
            QTimer.singleShot(500, app.quit)
        except Exception as exc:
            print(type(exc).__name__)
            app.exit(1)

    QTimer.singleShot(800, verify)
    code = app.exec()
    browser.close()
sys.exit(code)
