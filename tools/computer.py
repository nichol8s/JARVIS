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

    def notepad(self, text):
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
            children = []
            win32gui.EnumChildWindows(hwnd, lambda h, _: children.append(h), None)
            editors = [
                h
                for h in children
                if win32gui.GetClassName(h).lower()
                in ("richeditd2dpt", "edit", "richedit50w")
                and win32gui.IsWindowVisible(h)
            ]
            if len(editors) != 1:
                continue
            h = editors[0]
            if win32gui.SendMessage(h, win32con.WM_GETTEXTLENGTH, 0, 0):
                raise Refused("The new editor isn't empty. I left it unchanged.")
            if self.stop.is_set():
                raise InterruptedError()
            # Insert at the caret, without replacing the document or simulating hotkeys.
            win32gui.SendMessage(h, win32con.EM_REPLACESEL, 1, text)
            import ctypes

            buf = ctypes.create_unicode_buffer(len(text) * 2 + 3)
            ctypes.windll.user32.SendMessageW(
                ctypes.c_void_p(h), win32con.WM_GETTEXT, len(buf), buf
            )
            if buf.value == text:
                return "I verified the text in a new Notepad window."
            raise Refused("Notepad opened, but I couldn't verify the text.")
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
