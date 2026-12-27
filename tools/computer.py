"""Narrow Windows actions. Never inject text into an arbitrary foreground app."""

import os
import time
from pathlib import Path

import psutil
import win32gui
import win32con
import win32process
from tools.registry import Refused


class ScreenObserver:
    def windows(self, exe):
        found = []

        def visit(hwnd, _):
            if not win32gui.IsWindowVisible(hwnd):
                return
            try:
                pid = win32process.GetWindowThreadProcessId(hwnd)[1]
                if psutil.Process(
                    pid
                ).name().lower() == exe + ".exe" and win32gui.GetWindowText(hwnd):
                    found.append(hwnd)
            except psutil.Error:
                return

        win32gui.EnumWindows(visit, None)
        return found

    def inspect(self, hwnd):
        import pythoncom

        pythoncom.CoInitialize()
        try:
            from pywinauto import Desktop

            root = Desktop(backend="uia").window(handle=hwnd).wrapper_object()
            return [
                (c.element_info.control_type, c.element_info.name)
                for c in root.descendants(depth=9)[:400]
                if c.is_visible()
                and c.element_info.control_type in ("Button", "Text", "Window")
            ]
        finally:
            pythoncom.CoUninitialize()


class ComputerController:
    def __init__(self, stop):
        self.stop = stop
        self.screen = ScreenObserver()

    def notepad(self, text, cursor=None):
        import subprocess

        before = set(self.screen.windows("notepad"))
        executable = Path(os.environ["SystemRoot"]) / "System32/notepad.exe"
        subprocess.Popen([str(executable)], shell=False)
        for _ in range(45):
            if self.stop.wait(0.15):
                raise InterruptedError()
            current = set(self.screen.windows("notepad")) - before
            if len(current) != 1:
                continue
            hwnd = current.pop()
            return insert_empty_note(hwnd, text, self.stop, cursor=cursor)

        raise Refused(
            "I couldn't isolate a new empty Notepad window. No text was inserted."
        )

    def window(self, app, action):
        matches = self.screen.windows(app)
        if len(matches) != 1:
            raise Refused("I need exactly one matching window.")
        h = matches[0]
        if action == "focus":
            win32gui.ShowWindow(h, win32con.SW_RESTORE)
            win32gui.SetForegroundWindow(h)
            ok = win32gui.GetForegroundWindow() == h
        else:
            target = (
                win32con.SW_MINIMIZE if action == "minimize" else win32con.SW_MAXIMIZE
            )
            win32gui.ShowWindow(h, target)
            ok = (
                win32gui.IsIconic(h)
                if action == "minimize"
                else win32gui.GetWindowPlacement(h)[1] == 3
            )
        if not ok:
            raise Refused("Windows didn't confirm the requested state.")
        return f"Verified {action} for {app}."

    def monitor(self, app):
        import re

        until = time.monotonic() + 60
        target = None
        while time.monotonic() < until:
            if self.stop.is_set():
                raise InterruptedError()
            windows = self.screen.windows(app)
            if len(windows) != 1 or (target and target != windows[0]):
                raise Refused(
                    "The target window is missing or ambiguous. Monitoring stopped."
                )
            target = windows[0]
            items = self.screen.inspect(target)
            if not items:
                raise Refused("I couldn't read that window. Please take over.")
            if any(
                kind == "Button"
                and re.match(
                    r"^(allow|approve|continue|accept|yes|grant)\b", name, re.I
                )
                for kind, name in items
            ):
                raise Refused(
                    "A prompt needs your review. Handle it, then say Continue to recheck."
                )
            if any(
                kind == "Text"
                and name.lower()
                in ("task completed", "build succeeded", "build failed")
                for kind, name in items
            ):
                return (
                    "The window displays a completion status. Please check the result."
                )
            self.stop.wait(3)
        raise Refused("Monitoring timed out without a verified result.")


def find_notepad_editor(hwnd, timeout_s=3.0, stop=None):
    """Locate the active document editor inside classic or modern tabbed Windows 11 Notepad.

    Excludes search boxes, rename inputs, formatting toolbar fields, and hidden tabs.
    """
    end = time.monotonic() + max(0.0, timeout_s)
    valid_classes = ("richeditd2dpt", "edit", "richedit50w")
    while True:
        if stop and stop.is_set():
            raise InterruptedError()
        if not hwnd or not win32gui.IsWindow(hwnd):
            raise Refused("The Notepad window closed before typing.")
        children = []
        win32gui.EnumChildWindows(hwnd, lambda h, _: children.append(h), None)
        candidates = []
        for h in children:
            try:
                cls = win32gui.GetClassName(h).lower()
                if cls not in valid_classes or not win32gui.IsWindowVisible(h):
                    continue
                l, t, r, b = win32gui.GetWindowRect(h)
                w, ht = r - l, b - t
                if w < 100 or ht < 40:
                    continue
                parent = win32gui.GetParent(h)
                parent_cls = win32gui.GetClassName(parent).lower() if parent else ""
                is_doc_parent = parent_cls == "notepadtextbox"
                candidates.append((is_doc_parent, w * ht, h, (l, t, r, b)))
            except Exception:
                continue

        if len(candidates) == 1:
            return candidates[0][2], candidates[0][3]
        if len(candidates) > 1:
            # Prefer NotepadTextBox document editors over unrelated Edit inputs.
            doc_only = [c for c in candidates if c[0]]
            pool = doc_only or candidates
            if len(pool) == 1:
                return pool[0][2], pool[0][3]
            # Multi-tab fallback: match UIA active Document ('Text editor', visible, enabled, largest/focused).
            try:
                import pythoncom
                from pywinauto import Desktop

                pythoncom.CoInitialize()
                try:
                    root = Desktop(backend="uia").window(handle=hwnd).wrapper_object()
                    best = None
                    for item in root.descendants(control_type="Document"):
                        try:
                            el = item.element_info.element
                            if el.CurrentIsOffscreen or not el.CurrentIsEnabled:
                                continue
                            name = (item.element_info.name or "").strip().lower()
                            r = el.CurrentBoundingRectangle
                            area = max(0, r.right - r.left) * max(0, r.bottom - r.top)
                            score = (1 if el.CurrentHasKeyboardFocus else 0, 1 if name == "text editor" else 0, area)
                            if best is None or score > best[0]:
                                best = (score, int(item.element_info.handle or 0), (r.left, r.top, r.right, r.bottom))
                        except Exception:
                            continue
                    if best and best[1]:
                        return best[1], best[2]
                finally:
                    pythoncom.CoUninitialize()
            except Exception:
                pass
            pool.sort(key=lambda c: c[1], reverse=True)
            if len(pool) == 1 or pool[0][1] > pool[1][1] * 1.5:
                return pool[0][2], pool[0][3]
            raise Refused("Multiple Notepad editors are ambiguous. Focus the tab you want and retry.")

        if time.monotonic() >= end:
            raise Refused("Could not locate an active Notepad document editor.")
        if stop:
            if stop.wait(0.1):
                raise InterruptedError()
        else:
            time.sleep(0.1)


def insert_empty_note(hwnd, text, stop, cursor=None):
    from core.computer_use import StepTrace

    if hwnd not in ScreenObserver().windows("notepad"):
        raise Refused("Typing requires an empty Notepad window.")
    h, rect = find_notepad_editor(hwnd, timeout_s=3.0, stop=stop)
    if win32gui.SendMessage(h, win32con.WM_GETTEXTLENGTH, 0, 0):
        raise Refused("The new editor isn't empty. I left it unchanged.")
    c_start = c_arr = time.monotonic()
    # Move independent AI cursor to the ACTUAL Notepad editor & wait for arrival BEFORE typing!
    if cursor is not None and rect and rect[2] > rect[0] and rect[3] > rect[1]:
        cursor.on_status("Moving to Notepad editor")
        c_start, c_arr, _ = cursor.move_and_wait(rect, "Text editor", mode="ACTION", pulse=False, hwnd=hwnd, stop=stop)
    if stop.is_set():
        raise InterruptedError()
    action_ts = time.monotonic()
    if cursor is not None:
        cursor.on_status("Typing into Notepad")
    # Insert at the caret, without replacing the document or simulating hotkeys.
    win32gui.SendMessage(h, win32con.EM_REPLACESEL, 1, text)
    if cursor is not None:
        cursor.on_pulse("type")
    import ctypes

    buf = ctypes.create_unicode_buffer(len(text) * 2 + 3)
    ctypes.windll.user32.SendMessageW(
        ctypes.c_void_p(h), win32con.WM_GETTEXT, len(buf), buf
    )
    ok = buf.value == text
    if cursor is not None:
        cursor.traces.append(
            StepTrace("type_editor", "Notepad editor", rect, c_start, c_arr, action_ts, time.monotonic(), ok, "verified" if ok else "mismatch")
        )
    if ok:
        return "I verified the text in Notepad."
    raise Refused("Notepad opened, but I couldn't verify the text.")
