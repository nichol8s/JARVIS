"""Modular adapter for compatible MIT-licensed Freefall components on Windows.

Copyright (c) 2026 Freefall contributors (MIT License)
Adapted for JARVIS from https://github.com/walidboulanouar/freefall
Local source is loaded dynamically without duplicating Freefall into JARVIS or
starting competing UI, microphone, TTS, or LLM background services.
"""

from __future__ import annotations

import asyncio
import importlib
import logging
import os
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from threading import Event, Lock
from typing import Any

from PIL import Image

LOG = logging.getLogger(__name__)

DEFAULT_FREEFALL_PATH = Path(r"C:\collegeproject\freefall-main")
COMPATIBLE_MODULES = (
    "freefall.platforms",
    "freefall.commands",
    "freefall.instant",
    "freefall.elements",
    "freefall.capture.gate",
    "freefall.capture.displays_win",
    "freefall.act.events",
    "freefall.act.windows",
    "freefall.act.interrupt",
    "freefall.act.interrupt_win",
    "freefall.audio.vad",
    "freefall.decide.local",
    "freefall.safety.gate",
    "freefall.safety.system_items",
    "freefall.safety.terminal",
    "freefall.safety.permission_prompts",
    "freefall.providers.fake",
)
MACOS_ONLY_FEATURES = (
    "ScreenCaptureKit live stream",
    "pyobjc Cocoa/Quartz/ApplicationServices",
    "SwiftUI menu-bar app & companion overlay",
    "AVFoundation / CoreAudio / CoreMedia",
    "Apple Silicon on-device STT packaging (DMG)",
)
OPTIONAL_BLOCKERS = {
    "httpx": "Freefall remote/OpenAI-compatible HTTP providers (JARVIS uses local Ollama instead)",
    "cargo": "Compiling clients/windows Rust preview client from source",
}

GUIDE_VERBS = frozenset(
    {
        "say",
        "done",
        "note",
        "task",
        "wait",
        "inspect",
        "point_at",
        "el_point",
        "circle",
        "arrow",
        "highlight",
        "clear",
        "box",
        "ellipse",
        "line",
        "stroke",
        "step",
        "label",
        "card",
        "text",
        "pen",
        "marker",
        "erase",
        "answer",
    }
)


@dataclass(frozen=True)
class DisplayInfo:
    display_id: int
    x: int
    y: int
    width: int
    height: int
    scale: float
    is_main: bool


@dataclass(frozen=True)
class ActionVerdict:
    action: str  # allow | confirm | deny
    reason: str = ""
    raw: str = ""
    verb: str = ""


@dataclass(frozen=True)
class ExecutionResult:
    ok: bool
    summary: str
    executed: list[str] = field(default_factory=list)
    verdicts: list[ActionVerdict] = field(default_factory=list)
    screen_changed: bool | None = None
    error: str = ""
    duration_ms: float = 0.0


@dataclass(frozen=True)
class FreefallStatus:
    enabled: bool
    available: bool
    source_path: str
    version: str
    loaded_modules: tuple[str, ...]
    missing_modules: tuple[str, ...]
    optional_blockers: dict[str, str]
    macos_only: tuple[str, ...]
    error: str = ""


def resolve_source_path(configured: str = "") -> Path:
    raw = (configured or os.environ.get("JARVIS_FREEFALL_PATH", "")).strip()
    return Path(raw) if raw else DEFAULT_FREEFALL_PATH


class FreefallAdapter:
    """Lazy, thread-safe, loopback-safe adapter over local Freefall Python modules."""

    def __init__(self, source_path: str | Path = "", enabled: bool = True):
        self.enabled = bool(enabled)
        self.source_path = resolve_source_path(str(source_path) if source_path else "")
        self._lock = Lock()
        self._bootstrapped = False
        self._modules: dict[str, Any] = {}
        self._missing: list[str] = []
        self._error = ""
        self._version = ""
        self._change_gate = None
        self._safety_gate = None
        self._backend = None
        self._process: subprocess.Popen | None = None
        self._restart_count = 0
        self._max_restarts = 2
        self._last_restart_ts = 0.0
        self._connection_errors = 0
        self.startup_ms: float | None = None

    def _ensure_loaded(self) -> bool:
        if not self.enabled:
            self._error = "Freefall integration is disabled in Settings."
            return False
        if self._bootstrapped:
            return bool(self._modules.get("freefall.commands"))
        with self._lock:
            if self._bootstrapped:
                return bool(self._modules.get("freefall.commands"))
            t0 = time.perf_counter()
            src = self.source_path / "src"
            if not (src / "freefall" / "__init__.py").is_file():
                self._error = f"Freefall source not found at {self.source_path}"
                self._bootstrapped = True
                return False
            src_str = str(src)
            if src_str not in sys.path:
                sys.path.insert(0, src_str)
            loaded: dict[str, Any] = {}
            missing: list[str] = []
            for mod_name in COMPATIBLE_MODULES:
                try:
                    loaded[mod_name] = importlib.import_module(mod_name)
                except Exception as exc:
                    missing.append(f"{mod_name}: {type(exc).__name__}")
                    LOG.debug("freefall_module_unavailable module=%s err=%s", mod_name, exc)
            try:
                root_mod = importlib.import_module("freefall")
                self._version = str(getattr(root_mod, "__version__", "unknown"))
            except Exception:
                self._version = "unknown"
            self._modules = loaded
            self._missing = missing
            self._bootstrapped = True
            self.startup_ms = round((time.perf_counter() - t0) * 1000, 2)
            self._error = "" if "freefall.commands" in loaded else "Core Freefall modules could not be imported."
            return "freefall.commands" in loaded

    def status(self) -> FreefallStatus:
        if not self.enabled:
            self._error = "Freefall integration is disabled in Settings."
        available = self._ensure_loaded() if self.enabled else False
        blockers: dict[str, str] = {}
        try:
            importlib.import_module("httpx")
        except ImportError:
            blockers["httpx"] = OPTIONAL_BLOCKERS["httpx"]
        import shutil

        if not shutil.which("cargo"):
            blockers["cargo"] = OPTIONAL_BLOCKERS["cargo"]
        return FreefallStatus(
            enabled=self.enabled,
            available=available,
            source_path=str(self.source_path),
            version=self._version,
            loaded_modules=tuple(sorted(self._modules)),
            missing_modules=tuple(self._missing),
            optional_blockers=blockers,
            macos_only=MACOS_ONLY_FEATURES,
            error=self._error,
        )

    def available(self) -> bool:
        return self._ensure_loaded()

    def health_check(self) -> dict[str, Any]:
        st = self.status()
        displays = self.list_displays() if st.available else []
        return {
            "enabled": st.enabled,
            "available": st.available,
            "version": st.version,
            "startup_ms": self.startup_ms,
            "loaded_count": len(st.loaded_modules),
            "missing_count": len(st.missing_modules),
            "displays": len(displays),
            "connection_errors": self._connection_errors,
            "subprocess_running": bool(self._process and self._process.poll() is None),
            "error": st.error,
        }

    def capabilities(self) -> dict[str, bool]:
        ok = self._ensure_loaded()
        return {
            "command_grammar": ok and "freefall.commands" in self._modules,
            "instant_commands": ok and "freefall.instant" in self._modules,
            "change_gate": ok and "freefall.capture.gate" in self._modules,
            "display_enumeration": ok and "freefall.capture.displays_win" in self._modules,
            "safety_gate": ok and "freefall.safety.gate" in self._modules,
            "windows_sendinput": ok and sys.platform == "win32" and "freefall.act.windows" in self._modules,
            "windows_interrupt_hook": ok and sys.platform == "win32" and "freefall.act.interrupt_win" in self._modules,
            "energy_vad": ok and "freefall.audio.vad" in self._modules,
            "element_table": ok and "freefall.elements" in self._modules,
            "offline_demo": ok and "freefall.providers.fake" in self._modules,
            "macos_screencapturekit": False,
            "rust_windows_client_binary": False,
        }

    # --- Display & Geometry ---

    def list_displays(self) -> list[DisplayInfo]:
        if self._ensure_loaded() and "freefall.capture.displays_win" in self._modules:
            try:
                raw = self._modules["freefall.capture.displays_win"].list_displays()
                return [
                    DisplayInfo(
                        display_id=int(d.display_id),
                        x=int(d.x),
                        y=int(d.y),
                        width=int(d.width_pt),
                        height=int(d.height_pt),
                        scale=float(d.scale),
                        is_main=bool(d.is_main),
                    )
                    for d in raw
                ]
            except Exception as exc:
                LOG.debug("freefall_list_displays_failed err=%s", exc)
        if sys.platform == "win32":
            import win32api

            out: list[DisplayInfo] = []
            for idx, (hmon, _, rect) in enumerate(win32api.EnumDisplayMonitors(), start=1):
                info = win32api.GetMonitorInfo(hmon)
                l, t, r, b = rect
                out.append(
                    DisplayInfo(
                        display_id=idx,
                        x=l,
                        y=t,
                        width=r - l,
                        height=b - t,
                        scale=1.0,
                        is_main=bool(info.get("Flags", 0) & 1),
                    )
                )
            return out
        return []

    def cursor_position(self) -> tuple[int, int]:
        if self._ensure_loaded() and "freefall.capture.displays_win" in self._modules:
            try:
                x, y = self._modules["freefall.capture.displays_win"].cursor_position()
                return int(x), int(y)
            except Exception:
                pass
        if sys.platform == "win32":
            import win32api

            return win32api.GetCursorPos()
        return (0, 0)

    # --- Screen Change Gate ---

    def create_change_gate(self, threshold: float = 1.5, heartbeat_s: float = 2.0):
        if self._ensure_loaded() and "freefall.capture.gate" in self._modules:
            return self._modules["freefall.capture.gate"].ChangeGate(
                threshold=threshold, heartbeat_s=heartbeat_s
            )
        return _FallbackChangeGate(threshold=threshold, heartbeat_s=heartbeat_s)

    def check_screen_change(
        self, image: Image.Image, ts: float | None = None, *, threshold: float = 1.5, heartbeat_s: float = 2.0
    ) -> tuple[bool, bool, float, list[int]]:
        """Return (keep, changed, score, changed_rect)."""
        if self._change_gate is None:
            self._change_gate = self.create_change_gate(threshold=threshold, heartbeat_s=heartbeat_s)
        now = time.monotonic() if ts is None else ts
        keep, changed, score = self._change_gate.check(image, now)
        rect = list(getattr(self._change_gate, "rect", []) or [])
        return keep, changed, float(score), rect

    def reset_change_gate(self) -> None:
        self._change_gate = None

    # --- Instant Commands & Line Grammar ---

    def match_instant(
        self,
        text: str,
        *,
        app: str | None = None,
        width: int = 1920,
        height: int = 1080,
        pointer: tuple[int, int] | None = None,
    ) -> list[str] | None:
        if not self._ensure_loaded() or "freefall.instant" not in self._modules:
            return None
        mod = self._modules["freefall.instant"]
        try:
            intent = mod.match(text, platform="windows", app=app)
            if intent is None:
                return None
            return list(mod.plan(intent, width, height, pointer=pointer or self.cursor_position()))
        except Exception as exc:
            LOG.debug("freefall_instant_error err=%s", exc)
            return None

    def parse_lines(
        self,
        text: str,
        *,
        width: int = 1920,
        height: int = 1080,
        space: str = "pixels",
        elements: Any = None,
    ) -> list[Any]:
        if not self._ensure_loaded() or "freefall.commands" not in self._modules:
            return []
        parser_cls = self._modules["freefall.commands"].LineParser
        parser = parser_cls(width=width, height=height, space=space, elements=elements)
        payload = text if text.endswith("\n") else text + "\n"
        return [item for item in parser.feed(payload) if hasattr(item, "verb")]

    # --- Safety Gate ---

    def _get_safety_gate(self):
        if self._safety_gate is None:
            dec = self._modules["freefall.decide.local"].LocalDecider()
            # live=False makes SafetyGate report true verdicts (allow/confirm/deny)
            # without blocking on stdin; JARVIS DesktopAgent enforces authorization UI.
            self._safety_gate = self._modules["freefall.safety.gate"].SafetyGate(
                dec, platform="windows", live=False, confirmations=True
            )
        return self._safety_gate

    def check_safety(
        self, cmd_or_line: Any, *, mode: str = "ACTION", context: str = ""
    ) -> ActionVerdict:
        """Validate a command through Guide-mode verb rules and Freefall's SafetyGate."""
        mode_up = mode.upper()
        if isinstance(cmd_or_line, str):
            parsed = self.parse_lines(cmd_or_line)
            if not parsed:
                return ActionVerdict("deny", "Unrecognized command line.", raw=cmd_or_line)
            cmd = parsed[0]
        else:
            cmd = cmd_or_line
        verb = str(getattr(cmd, "verb", ""))
        raw = str(getattr(cmd, "raw", cmd_or_line))

        if mode_up == "GUIDE" and verb not in GUIDE_VERBS:
            return ActionVerdict("deny", f"Blocked in GUIDE mode: {verb} is not read-only.", raw=raw, verb=verb)

        if not self._ensure_loaded() or "freefall.safety.gate" not in self._modules:
            # Fail closed when safety module is unavailable for mutating commands.
            if verb in GUIDE_VERBS:
                return ActionVerdict("allow", "", raw=raw, verb=verb)
            return ActionVerdict("deny", "Freefall SafetyGate unavailable.", raw=raw, verb=verb)

        gate = self._get_safety_gate()
        try:
            verdict = asyncio.run(gate.check(cmd, frame=None, context=context))
            return ActionVerdict(
                action=str(verdict.action),
                reason=str(getattr(verdict, "reason", "") or ""),
                raw=raw,
                verb=verb,
            )
        except Exception as exc:
            LOG.warning("freefall_safety_check_failed err=%s", type(exc).__name__)
            return ActionVerdict("deny", "Safety check failed.", raw=raw, verb=verb)

    def validate_plan(
        self, lines: list[str], *, mode: str = "PREVIEW", context: str = "", width: int = 1920, height: int = 1080
    ) -> tuple[list[Any], list[ActionVerdict]]:
        commands = self.parse_lines("\n".join(lines), width=width, height=height)
        verdicts = [self.check_safety(cmd, mode=mode, context=context) for cmd in commands]
        return commands, verdicts

    # --- Offline Demo ---

    def run_offline_demo(self, width: int = 1280, height: int = 720) -> ExecutionResult:
        t0 = time.perf_counter()
        if not self._ensure_loaded() or "freefall.providers.fake" not in self._modules:
            return ExecutionResult(False, "Freefall offline demo unavailable.", error=self._error)
        fake_mod = self._modules["freefall.providers.fake"]
        provider = fake_mod.FakeProvider("demo")

        async def _collect():
            chunks = []
            async for ch in provider.stream([]):
                chunks.append(ch)
            return "".join(chunks)

        script = asyncio.run(_collect())
        cmds, verdicts = self.validate_plan(script.splitlines(), mode="PREVIEW", context="offline demo", width=width, height=height)
        ms = round((time.perf_counter() - t0) * 1000, 2)
        return ExecutionResult(
            ok=bool(cmds),
            summary=f"Offline demo parsed {len(cmds)} command(s) in dry-run mode; nothing executed.",
            executed=[c.raw for c in cmds],
            verdicts=verdicts,
            screen_changed=False,
            duration_ms=ms,
        )

    # --- Windows Input Execution (ACTION mode only) ---

    def _get_backend(self):
        if self._backend is None:
            if not self._ensure_loaded() or "freefall.act.windows" not in self._modules:
                raise RuntimeError("Freefall WindowsBackend unavailable.")
            self._backend = self._modules["freefall.act.windows"].WindowsBackend()
        return self._backend

    def execute_command(
        self,
        cmd: Any,
        *,
        stop: Event | None = None,
        screen_bounds: tuple[int, int, int, int] | None = None,
    ) -> str:
        """Execute a single ALREADY-AUTHORIZED Freefall Command via WindowsBackend."""
        if stop and stop.is_set():
            raise InterruptedError("Cancelled before execution.")
        verb = str(getattr(cmd, "verb", ""))
        if verb in ("say", "done", "note", "task", "point_at", "el_point", "clear", "highlight", "circle", "arrow"):
            return str(cmd.args.get("text") or cmd.args.get("label") or cmd.raw)
        if verb == "wait":
            ms = min(5000, max(0, int(cmd.args.get("ms", 100))))
            if stop:
                if stop.wait(ms / 1000.0):
                    raise InterruptedError("Cancelled during wait.")
            else:
                time.sleep(ms / 1000.0)
            return f"Waited {ms} ms."

        backend = self._get_backend()
        events_mod = self._modules["freefall.act.events"]
        OSEvent = events_mod.OSEvent

        def _check_bounds(x: float, y: float) -> None:
            if screen_bounds is None:
                return
            left, top, right, bottom = screen_bounds
            if not (left <= x <= right and top <= y <= bottom):
                raise ValueError(f"Coordinate ({int(x)}, {int(y)}) is outside target bounds.")

        if verb == "move":
            x, y = float(cmd.args["x"]), float(cmd.args["y"])
            _check_bounds(x, y)
            backend.post(OSEvent("mouse_move", x=x, y=y))
            return f"Moved pointer to ({int(x)}, {int(y)})."
        if verb in ("click", "double"):
            x, y = float(cmd.args["x"]), float(cmd.args["y"])
            _check_bounds(x, y)
            button = str(cmd.args.get("button", "left"))
            count = 2 if verb == "double" else int(cmd.args.get("count", 1))
            for _ in range(max(1, min(3, count))):
                if stop and stop.is_set():
                    raise InterruptedError()
                backend.post(OSEvent("mouse_down", x=x, y=y, button=button))
                time.sleep(0.02)
                backend.post(OSEvent("mouse_up", x=x, y=y, button=button))
                if count > 1:
                    time.sleep(0.06)
            return f"{'Double-clicked' if verb == 'double' else 'Clicked'} ({int(x)}, {int(y)})."
        if verb == "scroll":
            x, y = float(cmd.args["x"]), float(cmd.args["y"])
            dx, dy = int(cmd.args.get("dx", 0)), int(cmd.args.get("dy", 0))
            _check_bounds(x, y)
            backend.post(OSEvent("scroll", x=x, y=y, dx=dx, dy=dy))
            return f"Scrolled ({dx}, {dy}) at ({int(x)}, {int(y)})."
        if verb == "drag":
            x1, y1 = float(cmd.args["x1"]), float(cmd.args["y1"])
            x2, y2 = float(cmd.args["x2"]), float(cmd.args["y2"])
            _check_bounds(x1, y1)
            _check_bounds(x2, y2)
            backend.post(OSEvent("mouse_down", x=x1, y=y1, button="left"))
            steps = 8
            for i in range(1, steps + 1):
                if stop and stop.is_set():
                    backend.post(OSEvent("mouse_up", x=x1 + (x2 - x1) * i / steps, y=y1 + (y2 - y1) * i / steps, button="left"))
                    raise InterruptedError()
                backend.post(OSEvent("mouse_drag", x=x1 + (x2 - x1) * i / steps, y=y1 + (y2 - y1) * i / steps, button="left"))
                time.sleep(0.015)
            backend.post(OSEvent("mouse_up", x=x2, y=y2, button="left"))
            return f"Dragged ({int(x1)}, {int(y1)}) -> ({int(x2)}, {int(y2)})."
        if verb == "type":
            text = str(cmd.args.get("text", ""))
            if len(text) > 1000:
                raise ValueError("Refusing to type more than 1,000 characters in one step.")
            for ch in text:
                if stop and stop.is_set():
                    raise InterruptedError("Cancelled during typing.")
                backend.post(OSEvent("unicode", text=ch))
                time.sleep(0.012)
            return f"Typed {len(text)} character(s)."
        if verb == "press":
            keys = list(cmd.args.get("keys") or ())
            if not keys:
                raise ValueError("Empty key combo.")
            # Press modifiers/keys in order, release in reverse order.
            pressed: list[str] = []
            try:
                for key in keys:
                    if stop and stop.is_set():
                        raise InterruptedError()
                    backend.post(OSEvent("key_down", key=key))
                    pressed.append(key)
                    time.sleep(0.01)
            finally:
                for key in reversed(pressed):
                    try:
                        backend.post(OSEvent("key_up", key=key))
                    except Exception:
                        pass
            return f"Pressed {'+'.join(keys)}."
        raise ValueError(f"Unsupported desktop verb: {verb}")

    # --- Optional Interrupt Monitor (Double-Esc Killswitch) ---

    def start_interrupt_monitor(self, on_kill) -> Any | None:
        """Start listen-only Win32 double-Esc monitor for active ACTION tasks only."""
        if not self._ensure_loaded() or sys.platform != "win32":
            return None
        try:
            ks_mod = importlib.import_module("freefall.safety.killswitch")
            int_mod = self._modules["freefall.act.interrupt"]
            ks = ks_mod.KillSwitch()
            mon = int_mod.UserInputMonitor(ks, on_kill=on_kill)
            mon.start()
            if mon.error:
                LOG.debug("freefall_interrupt_monitor_error err=%s", mon.error)
                return None
            return mon
        except Exception as exc:
            LOG.debug("freefall_interrupt_monitor_unavailable err=%s", exc)
            return None

    def stop_interrupt_monitor(self, monitor: Any | None) -> None:
        if monitor is not None:
            try:
                monitor.stop()
            except Exception:
                pass

    # --- Optional Managed Subprocess Lifecycle (Loopback Only) ---

    def start_managed_brain(self, port: int = 8765, provider: str = "fake:demo") -> bool:
        """Optionally start a loopback-only Freefall brain subprocess with bounded restarts."""
        if not self._ensure_loaded():
            return False
        if self._process and self._process.poll() is None:
            return True
        now = time.monotonic()
        if now - self._last_restart_ts > 60:
            self._restart_count = 0
        if self._restart_count >= self._max_restarts:
            self._error = "Freefall brain restart limit reached."
            return False
        env = os.environ.copy()
        env["PYTHONPATH"] = str(self.source_path / "src")
        cmd = [
            sys.executable,
            "-m",
            "freefall",
            "serve",
            "--host",
            "127.0.0.1",
            "--port",
            str(int(port)),
            "--provider",
            provider,
            "--decider",
            "local",
        ]
        try:
            self._process = subprocess.Popen(
                cmd,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                shell=False,
            )
            self._restart_count += 1
            self._last_restart_ts = now
            return True
        except OSError as exc:
            self._connection_errors += 1
            self._error = f"Failed to start Freefall brain: {exc}"
            return False

    def stop_managed_brain(self) -> None:
        proc = self._process
        self._process = None
        if proc is None:
            return
        try:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=3.0)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass

    def close(self) -> None:
        self.stop_managed_brain()


class _FallbackChangeGate:
    """Minimal pure-Pillow fallback when Freefall source is unavailable."""

    def __init__(self, threshold: float = 1.5, heartbeat_s: float = 2.0):
        self.threshold = threshold
        self.heartbeat_s = heartbeat_s
        self.last_thumb = None
        self.last_kept_t = None
        self.rect: list[int] = []

    def check(self, img: Image.Image, t: float) -> tuple[bool, bool, float]:
        from PIL import ImageChops, ImageStat

        th = img.convert("L").resize((96, 60), Image.Resampling.BILINEAR)
        if self.last_thumb is None:
            score, changed = 255.0, True
            self.rect = [0, 0, img.width, img.height]
        else:
            score = float(ImageStat.Stat(ImageChops.difference(self.last_thumb, th)).mean[0])
            changed = score >= self.threshold
            self.rect = [0, 0, img.width, img.height] if changed else []
        heartbeat = self.last_kept_t is None or (t - self.last_kept_t) >= self.heartbeat_s
        keep = changed or heartbeat
        if keep:
            self.last_thumb = th
            self.last_kept_t = t
        return keep, changed, score
