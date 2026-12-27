import logging
from functools import lru_cache
import os
import platform
import re
import subprocess
from datetime import datetime
from pathlib import Path

import psutil
import winreg

SITES = {
    "youtube": "https://www.youtube.com/",
    "google": "https://www.google.com/",
    "github": "https://github.com/",
    "spotify web": "https://open.spotify.com/",
}
APPS = {
    "notepad": ("SystemRoot", "System32/notepad.exe"),
    "calculator": ("SystemRoot", "System32/calc.exe"),
    "brave": ("ProgramFiles", "BraveSoftware/Brave-Browser/Application/brave.exe"),
    "chrome": ("ProgramFiles", "Google/Chrome/Application/chrome.exe"),
    "edge": ("ProgramFiles(x86)", "Microsoft/Edge/Application/msedge.exe"),
    "vs code": ("LOCALAPPDATA", "Programs/Microsoft VS Code/Code.exe"),
    "spotify": ("APPDATA", "Spotify/Spotify.exe"),
}
LOG = logging.getLogger("TOOL")


SHELL_BLOCKLIST = {
    "powershell",
    "windows powershell",
    "pwsh",
    "cmd",
    "command prompt",
    "terminal",
    "windows terminal",
    "regedit",
    "registry editor",
    "taskmgr",
    "task manager",
    "control",
    "control panel",
    "bash",
    "wsl",
    "mmc",
}


def _clean_app_name(stem: str) -> str:
    low = re.sub(r"\s*\([^)]*\)$", "", stem).strip().lower()
    low = re.sub(r"\s+(?:x64|64-bit|32-bit)$", "", low).strip()
    return low


def _lnk_target(path: Path) -> Path | None:
    """Extract an existing .exe target path from a Windows .lnk without COM."""
    try:
        data = path.read_bytes()
    except OSError:
        return None
    for pattern in (
        rb"([A-Za-z]:\\[^\x00\r\n]{3,240}\.exe)\x00",
        rb"([A-Za-z]\x00:\x00\\\x00(?:[^\x00]\x00){3,240}\.\x00e\x00x\x00e\x00)\x00\x00",
    ):
        for match in re.finditer(pattern, data, re.IGNORECASE):
            raw = match.group(1)
            text = raw.decode("utf-16-le" if b"\x00" in raw else "mbcs", errors="ignore")
            cand = Path(text)
            try:
                if cand.is_absolute() and cand.is_file():
                    return cand
            except OSError:
                continue
    return None


@lru_cache(maxsize=1)
def discover_apps() -> dict[str, str]:
    """Build a safe installed-application index from Start Menu shortcuts and App Paths."""
    found: dict[str, str] = {}
    skip = ("uninstall", "unins", "readme", "manual", "help", "license", "documentation")
    roots = [
        Path(os.environ.get("ProgramData", "")) / "Microsoft/Windows/Start Menu/Programs",
        Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs",
    ]
    for root in roots:
        try:
            if not root.is_dir():
                continue
        except OSError:
            continue
        for dirpath, _, filenames in os.walk(root, onerror=lambda _: None):
            for filename in filenames:
                if not filename.lower().endswith(".lnk"):
                    continue
                lnk = Path(dirpath) / filename
                key = _clean_app_name(lnk.stem)
                if not key or key in SHELL_BLOCKLIST or any(bad in key for bad in skip):
                    continue
                target = _lnk_target(lnk)
                if target:
                    found.setdefault(key, str(target))
                    if key.startswith("microsoft "):
                        short = key.removeprefix("microsoft ")
                        if short not in SHELL_BLOCKLIST:
                            found.setdefault(short, str(target))

    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(hive, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths") as base:
                idx = 0
                while True:
                    try:
                        sub = winreg.EnumKey(base, idx)
                        idx += 1
                    except OSError:
                        break
                    try:
                        with winreg.OpenKey(base, sub) as k:
                            val, _ = winreg.QueryValueEx(k, "")
                        exe = Path(str(val).strip('"'))
                        if exe.is_file():
                            for kname in (_clean_app_name(exe.stem), _clean_app_name(Path(sub).stem)):
                                if kname and kname not in SHELL_BLOCKLIST:
                                    found.setdefault(kname, str(exe))
                    except OSError:
                        continue
        except OSError:
            continue
    return found


def launch(name: str, url: str | None = None) -> str:
    if url is not None and (
        name not in {"default", "brave", "chrome", "edge"} or url not in SITES.values()
    ):
        return "Unsupported browser or website."
    if name == "default" and url:
        os.startfile(url)
        return "Sent the website to your default browser."
    if name in APPS:
        base, relative = APPS[name]
        roots = [base]
        if name in {"brave", "chrome", "edge"}:
            roots = ["ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"]
        for root in roots:
            if not os.environ.get(root):
                continue
            path = Path(os.environ[root]) / relative
            if path.is_absolute() and path.is_file():
                if name == "calculator":
                    from tools.calculator import open_window
                    open_window(path)
                    return "Calculator window verified."
                subprocess.Popen([str(path)] + ([url] if url else []), shell=False)
                return f"Sent the website to {name}." if url else f"Started {name}."
        return f"I couldn't find {name} in the standard installation locations."
    if name == "paint":
        import shutil

        exe_paint = shutil.which("mspaint.exe")
        if exe_paint:
            subprocess.Popen([exe_paint], shell=False)
            return "Started paint."
    discovered = discover_apps()
    key = _clean_app_name(name)
    exe = discovered.get(key)
    if not exe:
        matches = [v for k, v in discovered.items() if key in k.split() or k.startswith(key + " ")]
        if len(matches) == 1:
            exe = matches[0]
    if exe and Path(exe).is_file():
        subprocess.Popen([exe], shell=False)
        return f"Started {name}."
    return "Unknown application."


def system_info() -> str:
    ram = psutil.virtual_memory()
    return (
        f"{platform.system()} {platform.release()} | CPU {psutil.cpu_percent(0.2)}% "
        f"({psutil.cpu_count()} logical processors) | "
        f"RAM {ram.percent}% of {ram.total / 2**30:.1f} GiB"
    )


def metric(cmd: str, announce) -> str | None:
    key = re.sub(
        r"^(?:(?:what(?:'s| is)|show(?: me)?|and|check|how much) )?(?:(?:my|the|current|available) )*",
        "",
        cmd,
    )
    if re.fullmatch(
        r"cpu(?: usage| load)? (?:and|&) (?:how much |available |my )?(?:ram|memory)(?: is available| available| usage| is free)?",
        key,
    ):
        announce("Checking CPU and RAM")
        cpu = psutil.cpu_percent(0.2)
        ram = psutil.virtual_memory()
        return f"CPU {cpu:g}%. RAM {ram.percent:g}% used, {ram.available / 2**30:.1f} GiB available."
    if key in {
        "system info",
        "system information",
        "system status",
        "basic system information",
    }:
        announce("Checking system status")
        return system_info()
    if key in {"cpu", "cpu status", "cpu usage", "cpu utilization", "cpu am i using"}:
        announce("Checking system status")
        return f"Your CPU usage is currently {psutil.cpu_percent(0.2)}%."
    if re.fullmatch(
        r"(ram|memory)( usage| am i using| is available| available| do i have)?", key
    ):
        announce("Checking system status")
        ram = psutil.virtual_memory()
        return f"RAM usage is {ram.percent}% with {ram.available / 2**30:.1f} GiB available."
    if key in {"disk", "disk usage", "disk space", "storage usage"}:
        announce("Checking system status")
        disk = psutil.disk_usage(Path.home().anchor)
        return f"Disk usage is {disk.percent}% with {disk.free / 2**30:.1f} GiB free."
    if key in {"battery", "battery level", "battery percentage", "battery status"}:
        announce("Checking system status")
        battery = psutil.sensors_battery()
        return (
            f"Battery is at {battery.percent:.0f}%."
            if battery
            else "No battery detected."
        )
    return None


def route(
    text: str, browser: str, announce=lambda label: None, allow_launch=True, *, readonly=False
) -> str | None:
    """Only direct user input enters this exact-match router."""
    cmd = re.sub(r"^jarvis[ ,]+", "", text.strip().lower()).rstrip(".?!")
    cmd = cmd.removeprefix("please ")
    cmd = {
        "how's my laptop doing": "system status",
        "how is my laptop doing": "system status",
        "is my cpu under load": "cpu usage",
        "do i have enough disk space": "disk usage",
    }.get(cmd, cmd)
    from tools.laptop import extra

    info = extra(cmd)
    if info:
        announce("Checking laptop")
        return info
    if cmd in {"date", "today's date", "what day is it", "what is today's date", "what's today's date"}:
        announce("Checking local date")
        return datetime.now().astimezone().strftime("It's %A, %B %d, %Y.")
    if cmd in {
        "time",
        "current time",
        "what time is it",
        "what's the time",
        "what is the time",
        "get current time",
        "what is the current time",
    }:
        LOG.info("get_time")
        announce("Checking local time")
        return datetime.now().astimezone().strftime("It's %I:%M %p on %A, %B %d.")
    if re.search(r"\b(cpu|ram|memory|battery|disk|storage|system)\b", cmd):
        result = metric(cmd, announce)
        if result:
            LOG.info("get_system_info")
            return result
    if readonly:
        return None
    action = re.fullmatch(r"(?:open|launch|start)\s+(.+)", cmd, flags=re.S)
    if action:
        target = action[1]
        if target not in APPS and target not in SITES:
            return "That isn't an approved app or site. Type /help for the list."
        if not allow_launch:
            return "Launching apps and sites is disabled in settings."
        if target in SITES or target in APPS:
            announce("Opening " + target.title())
        if target in SITES:
            LOG.info("open_website")
            return launch(browser, SITES[target])
        if target in APPS:
            LOG.info("open_application")
            return launch(target)
        return "That isn't an approved app or site. Type /help for the list."
    return None
