"""Real-time event, continuous session, streaming TTS chunker, and opt-in screen watcher.

Lightweight, zero-extra-dependency coordinator that attaches to JARVIS's single
existing voice listener, TTS queue, Ollama manager, and AI cursor — never
spawning competing engines or running GPU/vision inference while idle.
"""

from __future__ import annotations

import hashlib
import logging
import re
import threading
import time
from typing import Callable

LOG = logging.getLogger(__name__)

# Patterns that must never be spoken aloud during incremental TTS streaming.
_SKIP_SPEECH_RE = re.compile(
    r"^\s*(?:```|\{|\[|<think>|tool_call|{\"tool\"|{\"action\"|DEBUG:|INFO:|TRACEBACK)",
    re.I,
)
_SENTENCE_END_RE = re.compile(r"([.!?]+(?:\s+|$)|\n+)")
_ERROR_TITLE_RE = re.compile(r"\b(error|failed|exception|crash|not responding|cannot|unable to)\b", re.I)


class ConversationSession:
    """Continuous follow-up session so users don't repeat the wake word every turn."""

    def __init__(self, *, enabled: bool = True, timeout_s: float = 25.0):
        self.enabled = bool(enabled)
        self.timeout_s = max(5.0, min(180.0, float(timeout_s)))
        self._active = False
        self._last_turn_ts = 0.0
        self._turns = 0
        self._lock = threading.Lock()

    def start(self) -> None:
        with self._lock:
            self._active = True
            self._last_turn_ts = time.monotonic()

    def record_turn(self) -> None:
        with self._lock:
            self._active = True
            self._last_turn_ts = time.monotonic()
            self._turns += 1

    def end(self) -> None:
        with self._lock:
            self._active = False
            self._last_turn_ts = 0.0

    def remaining_s(self) -> float:
        with self._lock:
            if not self.enabled or not self._active:
                return 0.0
            left = self.timeout_s - (time.monotonic() - self._last_turn_ts)
            if left <= 0:
                self._active = False
                return 0.0
            return left

    def needs_wake_word(self) -> bool:
        return self.remaining_s() <= 0.0

    @property
    def turns(self) -> int:
        with self._lock:
            return self._turns


class SentenceChunker:
    """Incremental sentence-aware splitter for low-latency TTS with dedup & reasoning filter."""

    def __init__(self, *, min_chars: int = 18):
        self.min_chars = max(8, int(min_chars))
        self._buf = ""
        self._in_think = False
        self._seen: set[str] = set()

    def reset(self) -> None:
        self._buf = ""
        self._in_think = False
        self._seen.clear()

    def _clean_emit(self, raw: str) -> str | None:
        text = " ".join(raw.strip().split())
        if not text or _SKIP_SPEECH_RE.search(text):
            return None
        key = text.lower()
        if key in self._seen:
            return None
        self._seen.add(key)
        return text

    def feed(self, token: str) -> list[str]:
        if not token:
            return []
        self._buf += token
        # Strip <think>...</think> spans before emitting any spoken sentence.
        while True:
            if self._in_think:
                end = self._buf.lower().find("</think>")
                if end == -1:
                    return []
                self._buf = self._buf[end + 8 :]
                self._in_think = False
            start = self._buf.lower().find("<think>")
            if start == -1:
                break
            if start > 0:
                pre = self._buf[:start]
                self._buf = self._buf[start + 7 :]
                self._in_think = True
                return self.feed("") if not pre.strip() else [c for c in [self._clean_emit(pre)] if c]
            self._buf = self._buf[start + 7 :]
            self._in_think = True

        emitted: list[str] = []
        while True:
            m = _SENTENCE_END_RE.search(self._buf)
            if not m:
                break
            candidate = self._buf[: m.end()]
            if len(candidate.strip()) < self.min_chars and m.group(0).strip() != "\n":
                break
            self._buf = self._buf[m.end() :]
            cleaned = self._clean_emit(candidate)
            if cleaned:
                emitted.append(cleaned)
        return emitted

    def flush(self) -> list[str]:
        if self._in_think:
            self._buf = ""
            self._in_think = False
            return []
        cleaned = self._clean_emit(self._buf)
        self._buf = ""
        return [cleaned] if cleaned else []


def frame_digest(image) -> str:
    """Fast 16x16 grayscale digest to skip OCR/vision on unchanged screenshots."""
    try:
        small = image.convert("L").resize((16, 16))
        return hashlib.blake2b(small.tobytes(), digest_size=8).hexdigest()
    except Exception:
        return ""


class ProactiveMonitor:
    """Opt-in, cooldown-gated non-intrusive watcher for visible errors or task completions."""

    def __init__(self, *, enabled: bool = False, cooldown_s: float = 45.0):
        self.enabled = bool(enabled)
        self.cooldown_s = max(5.0, float(cooldown_s))
        self._last_sent: dict[str, float] = {}
        self.on_notice: Callable[[str], None] = lambda msg: None

    def inspect_window_change(self, app: str, title: str) -> str | None:
        if not self.enabled or not title:
            return None
        if not _ERROR_TITLE_RE.search(title):
            return None
        now = time.monotonic()
        key = f"{app.lower()}:{title[:60].lower()}"
        if now - self._last_sent.get(key, -1e9) < self.cooldown_s:
            return None
        self._last_sent[key] = now
        note = f"Noticed an error window in {app}: {title[:70]}. Say 'explain this error' if you want help."
        try:
            self.on_notice(note)
        except Exception:
            pass
        return note


class LiveScreenWatcher:
    """Opt-in lightweight foreground-window watcher (ZERO screenshots or GPU load when idle)."""

    def __init__(
        self,
        *,
        enabled: bool = False,
        poll_ms: int = 500,
        own_hwnds: Callable[[], set[int]] = set,
        on_change: Callable[[int, str, str], None] = lambda h, a, t: None,
    ):
        self.enabled = bool(enabled)
        self.poll_s = max(0.25, min(5.0, poll_ms / 1000.0))
        self.own_hwnds = own_hwnds
        self.on_change = on_change
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_sig: tuple[int, str, str] | None = None
        self.last_app = ""
        self.last_title = ""
        self.last_hwnd = 0
        self.changes_seen = 0

    def start(self) -> None:
        self.enabled = True
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="jarvis-screen-watch", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self.enabled = False
        self._stop.set()
        t, self._thread = self._thread, None
        if t and t.is_alive() and t is not threading.current_thread():
            t.join(timeout=1.5)

    def _loop(self) -> None:
        import psutil
        import win32gui
        import win32process

        while not self._stop.is_set() and self.enabled:
            try:
                hwnd = win32gui.GetForegroundWindow()
                own = self.own_hwnds() or set()
                if hwnd and hwnd not in own and win32gui.IsWindow(hwnd):
                    title = (win32gui.GetWindowText(hwnd) or "").strip()[:160]
                    pid = win32process.GetWindowThreadProcessId(hwnd)[1]
                    app = psutil.Process(pid).name().removesuffix(".exe")
                    sig = (hwnd, app, title)
                    if sig != self._last_sig:
                        self._last_sig = sig
                        self.last_hwnd, self.last_app, self.last_title = sig
                        self.changes_seen += 1
                        self.on_change(hwnd, app, title)
            except Exception:
                pass
            self._stop.wait(self.poll_s)


class RealtimeHub:
    """Single shared real-time coordinator linking session, screen watcher, proactive monitor & cancel."""

    def __init__(self, *, cancel_callbacks: list[Callable[[], None]] | None = None):
        self.session = ConversationSession()
        self.chunker = SentenceChunker()
        self.proactive = ProactiveMonitor(enabled=False)
        self.watcher = LiveScreenWatcher(enabled=False)
        self._cancel_callbacks = list(cancel_callbacks or [])
        self._last_frame_digest = ""

    def register_cancel(self, fn: Callable[[], None]) -> None:
        if fn not in self._cancel_callbacks:
            self._cancel_callbacks.append(fn)

    def cancel_all(self) -> None:
        self.chunker.reset()
        for fn in list(self._cancel_callbacks):
            try:
                fn()
            except Exception as exc:
                LOG.debug("cancel_callback_failed err=%s", exc)

    def configure(
        self,
        *,
        live_conversation: bool = True,
        conversation_timeout_s: int = 25,
        live_screen_awareness: bool = False,
        screen_poll_ms: int = 500,
        proactive_assistance: bool = False,
    ) -> None:
        self.session.enabled = bool(live_conversation)
        self.session.timeout_s = max(5.0, min(180.0, float(conversation_timeout_s)))
        self.proactive.enabled = bool(proactive_assistance)
        self.watcher.poll_s = max(0.25, min(5.0, screen_poll_ms / 1000.0))
        if live_screen_awareness:
            self.watcher.start()
        else:
            self.watcher.stop()

    def should_analyze_frame(self, image) -> bool:
        digest = frame_digest(image)
        if not digest:
            return True
        if digest == self._last_frame_digest:
            return False
        self._last_frame_digest = digest
        return True

    def shutdown(self) -> None:
        self.watcher.stop()
        self.session.end()
        self.chunker.reset()
