from pathlib import Path
import sys
from threading import Event

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from playwright.sync_api import sync_playwright
from tools.browser import executable
from tools.screen import foreground
from tools.windows_actions import close_tab

with sync_playwright() as pw:
    browser = pw.chromium.launch(headless=False, executable_path=executable("brave"))
    ctx = browser.new_context()
    first = ctx.new_page()
    first.set_content("<title>Jarvis verification first</title>")
    second = ctx.new_page()
    second.set_content("<title>Jarvis verification second</title>")
    second.bring_to_front()
    second.wait_for_timeout(500)
    from tools.computer import ScreenObserver

    matches = [
        foreground(h)
        for h in ScreenObserver().windows("brave")
        if "Jarvis verification second" in foreground(h).title
    ]
    assert len(matches) == 1
    active = matches[0]
    print(close_tab(active.hwnd, Event()))
    first.wait_for_timeout(300)
    assert ctx.pages == [first]
    browser.close()
