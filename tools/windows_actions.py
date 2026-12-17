import win32api
import win32con
import win32gui
from tools.registry import Refused
from tools.screen import foreground


def place_window(target, side):
    ctx = foreground(target)
    if (
        not ctx.title
        or ctx.app.lower() in {"explorer", "dwm", "sihost"}
        and win32gui.GetClassName(ctx.hwnd) in {"Progman", "WorkerW", "Shell_TrayWnd"}
    ):
        raise Refused("Choose an application window first.")
    monitor = win32api.MonitorFromWindow(ctx.hwnd, 2)
    x, y, r, b = win32api.GetMonitorInfo(monitor)["Work"]
    mid = (x + r) // 2
    left, right = (x, mid) if side == "left" else (mid, r)
    win32gui.ShowWindow(ctx.hwnd, win32con.SW_RESTORE)
    win32gui.SetWindowPos(
        ctx.hwnd,
        0,
        left,
        y,
        right - left,
        b - y,
        win32con.SWP_NOZORDER | win32con.SWP_NOACTIVATE,
    )
    actual = win32gui.GetWindowRect(ctx.hwnd)
    if max(abs(v - w) for v, w in zip(actual, (left, y, right, b))) > 12:
        raise Refused("Windows didn't confirm the requested window position.")
    return f"Moved {ctx.app} to the {side}."


def control_window(hwnd: int, action: str, app_label: str = "") -> str:
    """Apply verified close, minimize, maximize/fullscreen, or restore to a window."""
    if not hwnd or not win32gui.IsWindow(hwnd):
        raise Refused("No target application window is currently tracked.")
    ctx = foreground(hwnd)
    label = app_label or ctx.app
    act = action.lower()
    if act in ("maximize", "fullscreen"):
        win32gui.ShowWindow(hwnd, win32con.SW_MAXIMIZE)
        if win32gui.GetWindowPlacement(hwnd)[1] != win32con.SW_SHOWMAXIMIZED:
            raise Refused(f"Windows didn't confirm {act} for {label}.")
        return f"Expanded {label}."
    if act == "minimize":
        win32gui.ShowWindow(hwnd, win32con.SW_MINIMIZE)
        if not win32gui.IsIconic(hwnd):
            raise Refused(f"Windows didn't confirm minimize for {label}.")
        return f"Minimized {label}."
    if act == "restore":
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        try:
            win32gui.SetForegroundWindow(hwnd)
        except win32gui.error:
            pass
        return f"Restored {label}."
    if act == "close":
        win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
        return f"Requested {label} to close."
    raise Refused(f"Unsupported window action: {action}")


def close_tab(target, stop):
    import pythoncom
    from pywinauto import Desktop

    ctx = foreground(target)
    if ctx.app.lower() not in {"brave", "msedge", "chrome", "firefox"}:
        raise Refused("The selected window isn't a supported browser.")
    pythoncom.CoInitialize()
    try:
        root = Desktop(backend="uia").window(handle=ctx.hwnd)
        tabs = root.descendants(control_type="TabItem")
        selected = [t for t in tabs if t.is_selected()]
        if len(selected) != 1:
            raise Refused("Couldn't isolate the selected browser tab.")
        buttons = [
            b
            for b in selected[0].descendants(control_type="Button")
            if b.window_text().lower().startswith("close")
        ]
        if len(buttons) != 1:
            raise Refused("The tab's close control isn't available.")
        if stop.is_set():
            raise InterruptedError()
        buttons[0].invoke()
        for _ in range(20):
            if stop.wait(0.12):
                raise InterruptedError()
            if (
                not win32gui.IsWindow(ctx.hwnd)
                or len(root.descendants(control_type="TabItem")) == len(tabs) - 1
            ):
                return "Closed the selected tab."
        raise Refused(
            "The browser hasn't confirmed closure. Check for an unsaved-work prompt."
        )
    finally:
        pythoncom.CoUninitialize()
