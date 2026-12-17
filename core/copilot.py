"""Opt-in context-aware Desktop Copilot selection acquisition and verified replacement."""

from __future__ import annotations

from dataclasses import dataclass
import difflib
import logging
from pathlib import Path
import re
import time

import win32clipboard as clip
import win32con
import win32gui

from tools.registry import Refused
from tools.screen import accessible, foreground, write_clipboard

LOG = logging.getLogger("COPILOT")

SENSITIVE_PROCESSES = {
    "1password",
    "bitwarden",
    "keepass",
    "keepassxc",
    "lastpass",
    "dashlane",
    "credentialuibroker",
    "consent",
}

SENSITIVE_TITLE_RE = re.compile(
    r"\b(?:password|passkey|credential|signin|sign in|log in|login|inprivate|incognito|private browsing|secret key|seed phrase|recovery phrase|checkout|payment|billing|credit card|uac)\b",
    re.IGNORECASE,
)

CODE_PROCESSES = {
    "code",
    "antigravity",
    "devenv",
    "pycharm64",
    "cursor",
    "windsurf",
    "windowsterminal",
    "powershell",
    "pwsh",
    "cmd",
    "wt",
}

CODE_TITLE_EXT_RE = re.compile(
    r"\.(?:py|pyw|sql|js|jsx|ts|tsx|html|htm|css|json|ps1|psm1|qml|yaml|yml)\b",
    re.IGNORECASE,
)


@dataclass
class CopilotContext:
    hwnd: int
    app: str
    title: str
    selected: str
    context_kind: str  # "writing" | "code" | "terminal"
    language: str = ""
    caret_rect: tuple[int, int, int, int] | None = None
    via_clipboard: bool = False


def is_sensitive_window(app: str, title: str) -> bool:
    if (app or "").lower() in SENSITIVE_PROCESSES:
        return True
    return bool(SENSITIVE_TITLE_RE.search(title or ""))


def detect_context_kind(app: str, title: str, text: str = "") -> tuple[str, str]:
    app_low = (app or "").lower()
    t = title or ""
    if app_low in {"windowsterminal", "powershell", "pwsh", "cmd", "wt"}:
        return "terminal", "powershell"
    if m := CODE_TITLE_EXT_RE.search(t):
        ext = m.group(0).lower().lstrip(".")
        lang_map = {"py": "python", "pyw": "python", "js": "javascript", "jsx": "javascript", "ts": "typescript", "tsx": "typescript", "ps1": "powershell", "psm1": "powershell", "yml": "yaml"}
        return "code", lang_map.get(ext, ext)
    if app_low in CODE_PROCESSES:
        if "traceback" in (text or "").lower() or "ps " in (text or "").lower():
            return "terminal", "python"
        return "code", ""
    # Heuristic only on explicit code snippets when app isn't an IDE
    if text and re.search(r"^\s*(?:def |class |import |SELECT\b|function |const |import QtQuick)", text, re.MULTILINE):
        return "code", ""
    return "writing", ""


def _read_clipboard_safe() -> str:
    try:
        clip.OpenClipboard()
        try:
            if clip.IsClipboardFormatAvailable(win32con.CF_UNICODETEXT):
                return clip.GetClipboardData(win32con.CF_UNICODETEXT)[:8000]
        finally:
            clip.CloseClipboard()
    except Exception:
        pass
    return ""


def _caret_rect(hwnd: int) -> tuple[int, int, int, int] | None:
    """Safely query caret or focused selection bounds without inventing coordinates."""
    try:
        import pythoncom
        from pywinauto.uia_defines import IUIA

        pythoncom.CoInitialize()
        try:
            focus = IUIA().iuia.GetFocusedElement()
            if focus and not focus.CurrentIsPassword:
                rect = focus.CurrentBoundingRectangle
                if rect.right > rect.left and rect.bottom > rect.top and rect.right - rect.left < 700:
                    return (int(rect.left), int(rect.top), int(rect.right - rect.left), int(rect.bottom - rect.top))
        finally:
            pythoncom.CoUninitialize()
    except Exception:
        pass
    try:
        import win32process

        tid = win32process.GetWindowThreadProcessId(hwnd)[0]
        info = win32gui.GetGUIThreadInfo(tid)
        l, t, r, b = info["rcCaret"]
        if r > l or b > t:
            owner = info.get("hwndCaret") or hwnd
            pt1 = win32gui.ClientToScreen(owner, (l, t))
            pt2 = win32gui.ClientToScreen(owner, (max(r, l + 4), max(b, t + 16)))
            return (pt1[0], pt1[1], pt2[0] - pt1[0], pt2[1] - pt1[1])
    except Exception:
        pass
    return None


def acquire_selection(hwnd: int = 0, prefs=None) -> CopilotContext:
    """On-demand selection acquisition respecting privacy exclusions (no continuous logging)."""
    ctx = foreground(hwnd)
    if is_sensitive_window(ctx.app, ctx.title):
        raise Refused("Desktop assistance is paused on sensitive or private windows.")
    if prefs is not None and not getattr(prefs, "selected_access", True):
        raise Refused("Selected text access is disabled in Screen context settings.")
    if getattr(prefs, "accessibility", True):
        try:
            accessible(ctx, selection=True, visible=False)
        except Refused:
            pass
    selected = ctx.selected.strip()
    via_clip = False
    if not selected and prefs is not None and getattr(prefs, "clipboard_access", True):
        selected = _read_clipboard_safe().strip()
        via_clip = bool(selected)
    kind, lang = detect_context_kind(ctx.app, ctx.title, selected)
    return CopilotContext(
        hwnd=ctx.hwnd,
        app=ctx.app,
        title=ctx.title,
        selected=selected,
        context_kind=kind,
        language=lang,
        caret_rect=_caret_rect(ctx.hwnd),
        via_clipboard=via_clip,
    )


def format_diff_preview(original: str, suggested: str) -> str:
    """Return a concise readable unified/inline diff summary for user review."""
    orig_lines = original.strip().splitlines()
    sugg_lines = suggested.strip().splitlines()
    if len(orig_lines) <= 2 and len(sugg_lines) <= 2:
        return f"- {original.strip()}\n+ {suggested.strip()}"
    diff = list(difflib.unified_diff(orig_lines, sugg_lines, fromfile="original", tofile="suggested", lineterm="", n=2))
    return "\n".join(diff[:24]) or "(No changes)"


def replace_selection(hwnd: int, new_text: str, undo_stack: list | None = None) -> str:
    """Explicit user-approved replacement into verified target window (never automatic)."""
    if not hwnd or not win32gui.IsWindow(hwnd):
        raise Refused("Original target window is no longer open.")
    ctx = foreground(hwnd)
    if is_sensitive_window(ctx.app, ctx.title):
        raise Refused("Cannot insert text into a sensitive or private window.")
    prior_clip = _read_clipboard_safe()
    try:
        win32gui.SetForegroundWindow(hwnd)
    except win32gui.error as exc:
        raise Refused("Could not focus target application for replacement.") from exc
    time.sleep(0.08)
    if win32gui.GetForegroundWindow() != hwnd:
        raise Refused("Target application lost focus before replacement. Use Copy instead.")
    write_clipboard(new_text)
    import win32api

    win32api.keybd_event(win32con.VK_CONTROL, 0, 0, 0)
    win32api.keybd_event(ord("V"), 0, 0, 0)
    win32api.keybd_event(ord("V"), 0, win32con.KEYEVENTF_KEYUP, 0)
    win32api.keybd_event(win32con.VK_CONTROL, 0, win32con.KEYEVENTF_KEYUP, 0)
    time.sleep(0.06)
    if undo_stack is not None:
        undo_stack.append(hwnd)
    if prior_clip:
        try:
            write_clipboard(prior_clip)
        except Exception:
            pass
    LOG.info("copilot_replaced app=%s len=%d", ctx.app, len(new_text))
    return f"Updated selection in {ctx.app}."


def undo_last_replacement(hwnd: int) -> str:
    """Send verified Ctrl+Z to the target window where last replacement occurred."""
    if not hwnd or not win32gui.IsWindow(hwnd):
        raise Refused("Original target window is no longer open.")
    ctx = foreground(hwnd)
    if is_sensitive_window(ctx.app, ctx.title):
        raise Refused("Cannot undo in a sensitive window.")
    try:
        win32gui.SetForegroundWindow(hwnd)
    except win32gui.error as exc:
        raise Refused("Could not focus target window to undo.") from exc
    time.sleep(0.06)
    import win32api

    win32api.keybd_event(win32con.VK_CONTROL, 0, 0, 0)
    win32api.keybd_event(ord("Z"), 0, 0, 0)
    win32api.keybd_event(ord("Z"), 0, win32con.KEYEVENTF_KEYUP, 0)
    win32api.keybd_event(win32con.VK_CONTROL, 0, win32con.KEYEVENTF_KEYUP, 0)
    return f"Sent Undo to {ctx.app}."
