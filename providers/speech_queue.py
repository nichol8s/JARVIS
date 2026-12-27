"""A single ordered speech consumer per response. Only complete prose is queued."""

import logging
import re
from queue import Full, Queue
from threading import Event, Lock, Thread
from time import monotonic, perf_counter

from core.metrics import elapsed
from providers.tts import create_tts, prepare_speech

playback = Lock()
speaking_event = Event()
_last_playback_end = 0.0


def wait_for_playback_tail(stop: Event, guard_s: float = 0.28) -> None:
    """Wait briefly after TTS stops so the microphone never hears JARVIS's own voice."""
    while speaking_event.is_set() and not stop.is_set():
        stop.wait(0.04)
    remaining = guard_s - (monotonic() - _last_playback_end)
    if remaining > 0 and not stop.is_set():
        stop.wait(min(remaining, 0.4))


class SpeechQueue:
    def __init__(self, prefs, stop, factory=create_tts):
        self.mode = "Never" if prefs.mute or not prefs.speak_auto else prefs.voice_mode
        self.pending = ""
        self.stop = stop
        self.queue = Queue(maxsize=12)
        self.worker = None
        self.prefs = prefs
        self.factory = factory
        self.metrics = {}
        self.sent = False

    def feed(self, part, final=False):
        if (
            self.mode == "Never"
            or self.stop.is_set()
            or (self.mode == "Adaptive" and self.sent)
        ):
            return
        self.pending += part
        while self.pending:
            boundary = re.search(r"(?<=[.!?])\s+", self.pending)
            if final:
                end = len(self.pending)
            elif boundary and re.search(r"(?i)\b(?:dr|mr|ms|mrs|e\.g|i\.e|vs)\.$", self.pending[:boundary.start()]):
                return
            elif boundary and not any(
                c in self.pending[: boundary.end()] for c in ("|", "`", "[")
            ):
                end = boundary.end()
            else:
                return
            sentence, self.pending = self.pending[:end], self.pending[end:]
            text = prepare_speech(sentence, summaries_only=self.mode == "Adaptive")
            if self.mode == "Adaptive" and len(text) > 300:
                text = "The details are on screen."
            if text:
                try:
                    self.queue.put_nowait(text)
                except Full:
                    self.metrics["tts_segments_skipped"] = self.metrics.get("tts_segments_skipped", 0) + 1
                    continue
                self.sent = True
                if self.worker is None:
                    self.worker = Thread(target=self.consume, daemon=True)
                    self.worker.start()
                if self.mode == "Adaptive":
                    return

    def notify_verified(self):
        if self.worker and not self.stop.is_set():
            try:
                self.queue.put_nowait("Your document is ready.")
            except Full:
                pass

    def consume(self):
        start = perf_counter()

        def signal(kind, value=None):
            if kind == "speaking":
                self.metrics.setdefault("tts_playback_start_ms", elapsed(start))

        try:
            provider = self.factory(self.prefs)
            while (text := self.queue.get()) is not None:
                with playback:
                    if self.stop.is_set():
                        return
                    speaking_event.set()
                    try:
                        provider.speak(text, signal, self.stop)
                    finally:
                        global _last_playback_end
                        _last_playback_end = monotonic()
                        speaking_event.clear()
        except Exception as exc:
            self.metrics["tts_error"] = type(exc).__name__
            logging.getLogger(__name__).warning(
                "speech_failed type=%s", type(exc).__name__
            )
        finally:
            self.metrics["tts_total_ms"] = elapsed(start)

    def close(self):
        while self.worker and self.worker.is_alive():
            try:
                self.queue.put(None, timeout=0.1)
                break
            except Full:
                continue
        if self.worker:
            self.worker.join()
