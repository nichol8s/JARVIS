"""Reusable visual desktop workflows built on core.computer_use primitives.

Drives File Explorer, Windows Settings, Brave/Chromium browsers, and generic
UIA-accessible apps with strictly synchronized AI cursor choreography:
  observe -> find control -> move cursor -> await arrival -> act -> pulse -> verify.
"""

from __future__ import annotations

import logging
import os
import re
import subprocess
import time
from pathlib import Path
from threading import Event
from urllib.parse import quote_plus

from core.computer_use import (
    DesktopObserver,
    StepTrace,
    VisualActionResult,
    VisualCursorCoordinator,
    invoke_uia_control,
)
from tools.registry import Refused

LOG = logging.getLogger(__name__)

SETTINGS_PAGES = {
    "display": "ms-settings:display",
    "brightness": "ms-settings:display",
    "bluetooth": "ms-settings:bluetooth",
    "audio": "ms-settings:sound",
    "sound": "ms-settings:sound",
    "wifi": "ms-settings:network-wifi",
    "wi-fi": "ms-settings:network-wifi",
    "network": "ms-settings:network-status",
}

EXPLORER_FOLDERS = {
    "downloads": ("Downloads", Path.home() / "Downloads"),
    "documents": ("Documents", Path.home() / "Documents"),
    "desktop": ("Desktop", Path.home() / "Desktop"),
    "pictures": ("Pictures", Path.home() / "Pictures"),
    "music": ("Music", Path.home() / "Music"),
    "videos": ("Videos", Path.home() / "Videos"),
}


def _explorer_windows(own_hwnds=()) -> list[int]:
    import win32gui

    found = []
    own = set(own_hwnds or ())

    def _visit(hwnd, _):
        if hwnd in own or not win32gui.IsWindowVisible(hwnd):
            return
        try:
            if win32gui.GetClassName(hwnd) == "CabinetWClass":
                found.append(hwnd)
        except Exception:
            pass

    win32gui.EnumWindows(_visit, None)
    return found


def open_folder_visually(
    folder_name: str,
    cursor: VisualCursorCoordinator | None = None,
    stop: Event | None = None,
    own_hwnds=(),
) -> VisualActionResult:
    """Visibly open/activate File Explorer, glide AI cursor to folder nav item, invoke, and verify."""
    import win32con
    import win32gui

    key = folder_name.strip().lower()
    if key not in EXPLORER_FOLDERS:
        return VisualActionResult(False, f"Unsupported visual folder: {folder_name}", error="unsupported")
    label, target_path = EXPLORER_FOLDERS[key]
    if not target_path.is_dir():
        return VisualActionResult(False, f"{label} folder not found.", error="missing")

    traces: list[StepTrace] = []
    if cursor:
        cursor.on_status("Opening File Explorer")
    existing = _explorer_windows(own_hwnds)
    hwnd = existing[0] if existing else 0
    if not hwnd:
        pre = set(existing)
        subprocess.Popen([str(Path(os.environ["SystemRoot"]) / "explorer.exe")], shell=False)
        end = time.monotonic() + 5.0
        while time.monotonic() < end:
            if stop and stop.is_set():
                raise InterruptedError()
            diff = [h for h in _explorer_windows(own_hwnds) if h not in pre]
            if diff:
                hwnd = diff[0]
                break
            time.sleep(0.12)
    if not hwnd:
        # Honest native fallback (never fabricate a visual click!)
        os.startfile(target_path)
        return VisualActionResult(True, f"Opened {target_path} (native fallback; Explorer window did not appear).", fallback_used=True)

    try:
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        win32gui.SetForegroundWindow(hwnd)
    except Exception:
        pass
    time.sleep(0.2)

    # Check if already on the target folder
    current_title = (win32gui.GetWindowText(hwnd) or "").strip()
    if label.lower() in current_title.lower():
        if cursor:
            rect = win32gui.GetWindowRect(hwnd)
            c_start, c_arr, _ = cursor.move_and_wait(rect, label, mode="ACTION", pulse=True, hwnd=hwnd, stop=stop)
            traces.append(StepTrace("verify_folder", label, rect, c_start, c_arr, c_arr, time.monotonic(), True, "already_open"))
        return VisualActionResult(True, f"{label} is open.", traces=traces)

    # Try REAL visible UIA navigation item click inside Explorer sidebar!
    try:
        if cursor:
            cursor.on_status(f"Locating {label}")

        def _verified() -> bool:
            return label.lower() in (win32gui.GetWindowText(hwnd) or "").lower()

        trace = invoke_uia_control(
            hwnd,
            name=label,
            roles=("TreeItem", "ListItem", "Button", "Hyperlink"),
            cursor=cursor,
            label=label,
            stop=stop,
            verify=_verified,
            verify_timeout_s=2.5,
        )
        traces.append(trace)
        if trace.ok:
            return VisualActionResult(True, f"{label} is open.", traces=traces)
    except InterruptedError:
        raise
    except Exception as exc:
        LOG.debug("explorer_visual_nav_fallback folder=%s err=%s", label, exc)

    # Honest native fallback when sidebar item isn't exposed (e.g., collapsed nav pane).
    os.startfile(target_path)
    return VisualActionResult(
        True,
        f"Opened {target_path} (native fallback; sidebar item '{label}' unavailable).",
        traces=traces,
        fallback_used=True,
    )


def open_settings_visually(
    topic: str,
    cursor: VisualCursorCoordinator | None = None,
    stop: Event | None = None,
    highlight_query: str = "",
    own_hwnds=(),
) -> VisualActionResult:
    """Open Windows Settings to a target page, inspect UIA, and highlight/point cursor to control."""
    import win32con
    import win32gui

    key = topic.strip().lower()
    uri = SETTINGS_PAGES.get(key)
    if not uri:
        return VisualActionResult(False, f"Unsupported Settings page: {topic}", error="unsupported")
    if cursor:
        cursor.on_status(f"Opening {topic.title()} settings")
    os.startfile(uri)

    hwnd = 0
    end = time.monotonic() + 6.0
    while time.monotonic() < end:
        if stop and stop.is_set():
            raise InterruptedError()
        for w in DesktopObserver.list_windows(own_hwnds):
            if w["title"].lower() == "settings" and "applicationframehost" in w["app"].lower():
                hwnd = w["hwnd"]
                break
        if hwnd:
            break
        time.sleep(0.15)
    if not hwnd:
        return VisualActionResult(True, f"Dispatched {topic} settings (window handle not verified).", fallback_used=True)

    try:
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        win32gui.SetForegroundWindow(hwnd)
    except Exception:
        pass
    time.sleep(0.45)

    traces: list[StepTrace] = []
    if highlight_query:
        ctrl = DesktopObserver.find_control(hwnd, highlight_query, own_hwnds=own_hwnds)
        if ctrl:
            c_start, c_arr, _ = cursor.move_and_wait(ctrl.bounds, ctrl.name[:24], mode="GUIDE", pulse=False, hwnd=hwnd, stop=stop) if cursor else (time.monotonic(), time.monotonic(), True)
            traces.append(StepTrace("highlight_control", ctrl.name, ctrl.bounds, c_start, c_arr, c_arr, time.monotonic(), True, "highlighted"))
            return VisualActionResult(True, f"Here is {ctrl.name}.", traces=traces)

    rect = win32gui.GetWindowRect(hwnd)
    if cursor:
        c_start, c_arr, _ = cursor.move_and_wait(rect, f"{topic.title()} settings", mode="GUIDE", pulse=False, hwnd=hwnd, stop=stop)
        traces.append(StepTrace("open_settings", topic, rect, c_start, c_arr, c_arr, time.monotonic(), True, "opened"))
    return VisualActionResult(True, f"{topic.title()} settings is open.", traces=traces)


SAFE_OPEN_EXTENSIONS = frozenset(
    {
        ".pdf", ".txt", ".md", ".csv", ".json", ".xml", ".log",
        ".docx", ".doc", ".rtf", ".odt", ".xlsx", ".xls", ".ods", ".pptx", ".ppt", ".odp",
        ".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".svg",
        ".mp3", ".wav", ".m4a", ".mp4", ".mkv", ".webm", ".avi",
    }
)

FILE_KIND_EXTENSIONS = {
    "pdf": (".pdf",),
    "pdfs": (".pdf",),
    "image": (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"),
    "images": (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"),
    "photo": (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"),
    "picture": (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"),
    "word": (".docx", ".doc", ".rtf", ".odt"),
    "docx": (".docx",),
    "doc": (".doc", ".docx"),
    "excel": (".xlsx", ".xls", ".csv", ".ods"),
    "spreadsheet": (".xlsx", ".xls", ".csv", ".ods"),
    "xlsx": (".xlsx",),
    "powerpoint": (".pptx", ".ppt", ".odp"),
    "presentation": (".pptx", ".ppt", ".odp"),
    "pptx": (".pptx",),
    "text": (".txt", ".md", ".log", ".rtf"),
    "txt": (".txt",),
    "markdown": (".md",),
    "md": (".md",),
    "csv": (".csv",),
    "video": (".mp4", ".mkv", ".webm", ".avi"),
    "audio": (".mp3", ".wav", ".m4a"),
    "file": tuple(sorted(SAFE_OPEN_EXTENSIONS)),
    "document": (".pdf", ".docx", ".doc", ".txt", ".md", ".rtf", ".odt"),
}


def find_and_open_file_visually(
    folder: str | Path,
    kind: str = "pdf",
    *,
    open_file: bool = True,
    cursor: VisualCursorCoordinator | None = None,
    stop: Event | None = None,
    own_hwnds=(),
) -> VisualActionResult:
    """Visibly navigate Explorer -> folder -> locate newest matching file -> move AI cursor -> open -> verify."""
    import win32con
    import win32gui

    stop = stop or Event()
    own = set(own_hwnds or ())
    kind_key = (kind or "pdf").strip().lower().removeprefix(".").removesuffix(" file").removesuffix(" document")
    exts = FILE_KIND_EXTENSIONS.get(kind_key)
    if exts is None and re.fullmatch(r"[a-z0-9]{1,6}", kind_key):
        cand = "." + kind_key
        if cand in SAFE_OPEN_EXTENSIONS:
            exts = (cand,)
    if not exts:
        return VisualActionResult(False, f"Unsupported or unsafe file type '{kind}'.", error="unsupported_type")

    kind_label = kind_key.upper() if kind_key in ("pdf", "txt", "csv", "md", "docx", "doc", "xlsx", "pptx") else kind_key
    traces: list[StepTrace] = []

    # 1. Resolve target folder & visually navigate File Explorer when it is a known folder.
    if isinstance(folder, Path):
        target_dir = folder.resolve()
        display_name = target_dir.name
    else:
        fkey = folder.strip().lower().removesuffix(" folder")
        if fkey in EXPLORER_FOLDERS:
            display_name, target_dir = EXPLORER_FOLDERS[fkey]
        else:
            from tools.filesystem import FileSystemController

            target_dir = FileSystemController().resolve_folder(folder)
            display_name = target_dir.name

    if not target_dir.is_dir():
        return VisualActionResult(False, f"Folder '{display_name}' was not found.", error="missing_folder")

    explorer_hwnd = 0
    if not isinstance(folder, Path) and folder.strip().lower().removesuffix(" folder") in EXPLORER_FOLDERS:
        nav_res = open_folder_visually(
            folder.strip().lower().removesuffix(" folder"),
            cursor=cursor,
            stop=stop,
            own_hwnds=own,
        )
        traces.extend(nav_res.traces)
        for h in _explorer_windows(own):
            if display_name.lower() in (win32gui.GetWindowText(h) or "").lower():
                explorer_hwnd = h
                break
        if not explorer_hwnd:
            existing = _explorer_windows(own)
            explorer_hwnd = existing[0] if existing else 0
    else:
        if cursor:
            cursor.on_status(f"Opening {display_name}")
        pre = set(_explorer_windows(own))
        os.startfile(target_dir)
        end = time.monotonic() + 5.0
        while time.monotonic() < end:
            if stop.is_set():
                raise InterruptedError()
            wins = _explorer_windows(own)
            hit = next((h for h in wins if display_name.lower() in (win32gui.GetWindowText(h) or "").lower()), 0)
            if not hit:
                fresh = [h for h in wins if h not in pre]
                hit = fresh[0] if fresh else 0
            if hit:
                explorer_hwnd = hit
                break
            time.sleep(0.12)

    if explorer_hwnd:
        try:
            win32gui.ShowWindow(explorer_hwnd, win32con.SW_RESTORE)
            win32gui.SetForegroundWindow(explorer_hwnd)
        except Exception:
            pass
        time.sleep(0.35)

    # 2. Identify matching files from real filesystem Date Modified metadata (ignore dirs/symlinks).
    candidates: list[tuple[float, str, Path]] = []
    for entry in target_dir.iterdir():
        try:
            if not entry.is_file() or entry.is_symlink():
                continue
            if entry.name.startswith(".") or entry.suffix.lower() not in exts:
                continue
            candidates.append((entry.stat().st_mtime, entry.name.lower(), entry.resolve()))
        except OSError:
            continue

    if not candidates:
        return VisualActionResult(
            False,
            f"No {kind_label} files found in {display_name}.",
            traces=traces,
            error="no_matches",
        )

    candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
    best_mtime, _, newest = candidates[0]
    tied = [p.name for mt, _, p in candidates if abs(mt - best_mtime) < 1e-6]
    tie_note = f" (tied on modified time with {', '.join(tied[1:3])}; selected {newest.name})" if len(tied) > 1 else ""

    if newest.suffix.lower() not in SAFE_OPEN_EXTENSIONS:
        return VisualActionResult(False, f"Refused to open unsafe file type '{newest.suffix}'.", traces=traces, error="unsafe_extension")

    # 3. Locate the actual file item in the visible Explorer UIA tree (with bounded scrolling).
    file_ctrl = None
    if explorer_hwnd:
        if cursor:
            cursor.on_status(f"Locating {newest.name}")
        for attempt in range(4):
            if stop.is_set():
                raise InterruptedError()
            file_ctrl = DesktopObserver.find_control(
                explorer_hwnd,
                newest.name,
                roles=("ListItem", "DataItem", "TreeItem", "Text"),
                own_hwnds=own,
            )
            if file_ctrl is None:
                file_ctrl = DesktopObserver.find_control(
                    explorer_hwnd,
                    newest.stem,
                    roles=("ListItem", "DataItem", "TreeItem", "Text"),
                    own_hwnds=own,
                )
            if file_ctrl is not None:
                break
            # Scroll the Explorer window downward to reveal off-screen files.
            if attempt < 3:
                try:
                    from providers.freefall import FreefallAdapter

                    ff = FreefallAdapter()
                    if ff.available():
                        l, t, r, b = win32gui.GetWindowRect(explorer_hwnd)
                        backend = ff._get_backend()
                        OSEvent = ff._modules["freefall.act.events"].OSEvent
                        backend.post(OSEvent("scroll", x=float((l + r) // 2), y=float((t + b) // 2), dx=0, dy=-5))
                        time.sleep(0.25)
                except Exception:
                    break

    bounds = file_ctrl.bounds if file_ctrl else (win32gui.GetWindowRect(explorer_hwnd) if explorer_hwnd else (0, 0, 100, 100))

    # 4. Move the independent JARVIS cursor to the actual file & await REAL arrival event!
    mode = "ACTION" if open_file else "GUIDE"
    if cursor:
        cursor.on_status(f"{'Opening' if open_file else 'Highlighting'} {newest.name}")
        c_start, c_arr, _ = cursor.move_and_wait(bounds, newest.name[:24], mode=mode, pulse=False, hwnd=explorer_hwnd, stop=stop)
    else:
        c_start = c_arr = time.monotonic()

    if stop.is_set():
        raise InterruptedError()

    if not open_file:
        tr = StepTrace("highlight_file", newest.name, bounds, c_start, c_arr, c_arr, time.monotonic(), True, "highlighted" if file_ctrl else "folder_fallback")
        traces.append(tr)
        if cursor:
            cursor.traces.append(tr)
        return VisualActionResult(
            True,
            f"Newest {kind_label} in {display_name}: {newest.name}.{tie_note}",
            traces=traces,
            fallback_used=file_ctrl is None,
        )

    # 5. Snapshot open windows, execute real open AFTER cursor arrival, and verify viewer opened!
    pre_wins = {w["hwnd"] for w in DesktopObserver.list_windows(own)}
    action_ts = time.monotonic()
    opened_via = "startfile"
    if file_ctrl and explorer_hwnd:
        try:
            # Try UIA Invoke on the located file item first; fall back safely to os.startfile.
            import pythoncom
            from pywinauto import Desktop

            pythoncom.CoInitialize()
            try:
                root = Desktop(backend="uia").window(handle=explorer_hwnd).wrapper_object()
                for c in root.descendants():
                    cname = str(c.element_info.name or "").strip().lower()
                    if cname == newest.name.lower() or cname == newest.stem.lower():
                        fn = getattr(c, "invoke", None)
                        if callable(fn):
                            fn()
                            opened_via = "uia_invoke"
                        break
            finally:
                pythoncom.CoUninitialize()
        except Exception:
            opened_via = "startfile"

    if opened_via != "uia_invoke":
        os.startfile(str(newest))
    if cursor:
        cursor.on_pulse("click")

    # 6. Verify viewer window actually opened!
    verified = False
    viewer_title = ""
    end = time.monotonic() + 4.5
    stem_low = newest.stem.lower()
    name_low = newest.name.lower()
    while time.monotonic() < end:
        if stop.is_set():
            raise InterruptedError()
        wins = DesktopObserver.list_windows(own)
        for w in wins:
            t_low = w["title"].lower()
            if (stem_low in t_low or name_low in t_low) and w["hwnd"] != explorer_hwnd:
                verified = True
                viewer_title = w["title"]
                break
        if verified:
            break
        fresh = [w for w in wins if w["hwnd"] not in pre_wins and w["hwnd"] != explorer_hwnd]
        if fresh:
            # Confirm it isn't just a transient empty shell host.
            cand_w = fresh[0]
            if cand_w["app"].lower() not in ("explorer", "searchhost", "shellexperiencehost"):
                verified = True
                viewer_title = cand_w["title"]
                break
        time.sleep(0.18)

    tr = StepTrace(
        "open_file",
        newest.name,
        bounds,
        c_start,
        c_arr,
        action_ts,
        time.monotonic(),
        verified,
        f"{opened_via}:{'verified' if verified else 'dispatched'}",
    )
    traces.append(tr)
    if cursor:
        cursor.traces.append(tr)

    if verified:
        msg = f"Opened {newest.name} from {display_name}.{tie_note}"
    else:
        msg = f"Found and launched {newest.name} from {display_name}, but could not confirm the viewer window yet.{tie_note}"
    return VisualActionResult(verified, msg, traces=traces, fallback_used=file_ctrl is None)


def browser_search_visually(
    browser_name: str,
    query: str,
    cursor: VisualCursorCoordinator | None = None,
    stop: Event | None = None,
    own_hwnds=(),
) -> VisualActionResult:
    """Launch/activate Chromium browser, move AI cursor to Address bar, type query, Enter, and verify."""
    import ctypes
    import win32con
    import win32gui
    from tools.local import APPS

    bkey = browser_name.lower() if browser_name.lower() in ("brave", "chrome", "edge") else "brave"
    exe_map = {"brave": "brave", "chrome": "chrome", "edge": "msedge"}
    target_exe = exe_map[bkey]
    own = set(own_hwnds or ())

    def _find_browser_hwnd() -> int:
        for w in DesktopObserver.list_windows(own):
            if w["app"].lower() == target_exe:
                return w["hwnd"]
        return 0

    hwnd = _find_browser_hwnd()
    if not hwnd:
        if cursor:
            cursor.on_status(f"Opening {bkey.title()}")
        _, rel = APPS[bkey]
        exe_path = None
        for env_root in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            base = os.environ.get(env_root)
            if base and (cand := Path(base) / rel).is_file():
                exe_path = cand
                break
        if exe_path is None:
            return VisualActionResult(False, f"{bkey.title()} is not installed in standard locations.", error="missing")
        subprocess.Popen([str(exe_path)], shell=False)
        end = time.monotonic() + 7.0
        while time.monotonic() < end:
            if stop and stop.is_set():
                raise InterruptedError()
            hwnd = _find_browser_hwnd()
            if hwnd:
                break
            time.sleep(0.15)
    if not hwnd:
        raise Refused(f"Could not verify {bkey.title()} window.")

    try:
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        win32gui.SetForegroundWindow(hwnd)
    except Exception:
        pass
    time.sleep(0.35)

    # Locate the real Address and search bar via UIA!
    if cursor:
        cursor.on_status("Locating address bar")
    addr = DesktopObserver.find_control(hwnd, "Address and search bar", roles=("Edit", "ComboBox"), own_hwnds=own)
    if addr is None:
        return VisualActionResult(False, f"Opened {bkey.title()}, but could not locate the address bar.", error="no_address_bar")

    before_title = (win32gui.GetWindowText(hwnd) or "").strip()
    c_start, c_arr, _ = (
        cursor.move_and_wait(addr.bounds, "Address bar", mode="ACTION", pulse=False, hwnd=hwnd, stop=stop)
        if cursor
        else (time.monotonic(), time.monotonic(), True)
    )
    if stop and stop.is_set():
        raise InterruptedError()
    if win32gui.GetForegroundWindow() != hwnd:
        try:
            win32gui.SetForegroundWindow(hwnd)
        except Exception:
            pass
    action_ts = time.monotonic()

    # Use Freefall WindowsBackend SendInput for reliable Ctrl+L -> type URL -> Enter!
    from providers.freefall import FreefallAdapter

    ff = FreefallAdapter()
    if not ff.available():
        return VisualActionResult(False, "Freefall input backend unavailable for browser typing.", error="no_backend")
    backend = ff._get_backend()
    OSEvent = ff._modules["freefall.act.events"].OSEvent
    url = f"https://www.google.com/search?q={quote_plus(query)}"
    # Focus address bar safely with Ctrl+L
    backend.post(OSEvent("key_down", key="control"))
    backend.post(OSEvent("key_down", key="l"))
    backend.post(OSEvent("key_up", key="l"))
    backend.post(OSEvent("key_up", key="control"))
    time.sleep(0.08)
    for ch in url:
        if stop and stop.is_set():
            raise InterruptedError()
        backend.post(OSEvent("unicode", text=ch))
    backend.post(OSEvent("key_down", key="return"))
    backend.post(OSEvent("key_up", key="return"))
    if cursor:
        cursor.on_pulse("click")

    # Wait for browser title to change as verification
    verified = False
    end = time.monotonic() + 5.0
    while time.monotonic() < end:
        if stop and stop.is_set():
            raise InterruptedError()
        now_title = (win32gui.GetWindowText(hwnd) or "").strip()
        if now_title and (now_title != before_title or query.lower().split()[0] in now_title.lower()):
            verified = True
            break
        time.sleep(0.15)
    trace = StepTrace("browser_search", "Address bar", addr.bounds, c_start, c_arr, action_ts, time.monotonic(), verified, "verified" if verified else "navigated")
    if cursor:
        cursor.traces.append(trace)
    return VisualActionResult(
        ok=verified,
        summary=f"Searched {bkey.title()} for {query}." if verified else f"Sent search for {query} to {bkey.title()}; page title did not confirm yet.",
        traces=[trace],
    )
