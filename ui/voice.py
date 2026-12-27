"""Local recognition and Windows SAPI. Audio is never written to disk."""

import json
from functools import lru_cache
from threading import Lock

from config.settings import ROOT
from providers.tts import SapiTTS

MODEL = ROOT / "data/models/vosk-model-small-en-us-0.15"
MIC = Lock()
Sapi = SapiTTS


@lru_cache(maxsize=1)
def model():
    import vosk

    vosk.SetLogLevel(-1)
    return vosk.Model(str(MODEL))


from providers.speech import Whisper, Vosk, capture, needs_review, normalize


_last_voice_query = ("", 0.0)


def _is_duplicate_transcript(text: str, window_s: float = 1.2) -> bool:
    import time

    global _last_voice_query
    norm = " ".join(text.lower().split())
    now = time.monotonic()
    prev_text, prev_ts = _last_voice_query
    _last_voice_query = (norm, now)
    return bool(norm) and norm == prev_text and (now - prev_ts) < window_s


def _resolve_input_device(sd, device=""):
    if not device:
        return None
    try:
        idx = int(device)
        info = sd.query_devices(idx)
        if info and info.get("max_input_channels", 0) > 0:
            return idx
    except Exception:
        pass
    return None


def listen(send, stop, device="", wake=False, engine="Whisper", quality="base.en", endpoint_frames=9):
    import sounddevice as sd
    from vosk import KaldiRecognizer

    from time import perf_counter
    from core.metrics import elapsed, mark
    from providers.speech_queue import wait_for_playback_tail

    if not wake:
        wait_for_playback_tail(stop)
    if stop.is_set():
        return
    start = perf_counter()
    incremental = Vosk() if not wake and engine == "Vosk" else None
    if incremental:
        mark(stt_ready_ms=elapsed(start))
    input_device = _resolve_input_device(sd, device)
    with MIC:
        if stop.is_set():
            return
        if wake:
            recognizer = KaldiRecognizer(model(), 16000)
            recognizer.SetGrammar('["jarvis", "[unk]"]')
        with sd.RawInputStream(
            samplerate=16000,
            channels=1,
            dtype="int16",
            blocksize=1280,
            device=input_device,
        ) as stream:
            if wake:
                while not stop.is_set():
                    data, _ = stream.read(1280)
                    if recognizer.AcceptWaveform(bytes(data)):
                        if (
                            json.loads(recognizer.Result()).get("text", "").strip()
                            == "jarvis"
                        ):
                            send("wake")
                            return
                return
            send("listening")
            mark(voice_activation_ms=elapsed(start))
            pcm, clipped = capture(stream, send, stop, incremental, endpoint_frames)
    if stop.is_set():
        return
    send("transcribing", "Transcribing…")
    if not pcm:
        send("query", "")
        return
    try:
        start = perf_counter()
        from providers.lifecycle import engine as lifecycle, check_headroom

        while not lifecycle.lock.acquire(timeout=0.1):
            if stop.is_set():
                return
        try:
            if stop.is_set():
                return
            check_headroom()
            provider = incremental or (Whisper(quality) if engine == "Whisper" else Vosk())
            if not incremental:
                mark(stt_ready_ms=elapsed(start))
            start = perf_counter()
            raw, confidence = provider.recognize(b"" if incremental else pcm)
        finally:
            lifecycle.lock.release()
    except (ImportError, FileNotFoundError, RuntimeError, OSError, Exception) as exc:
        if exc.__class__.__name__ != "ProviderError" and not isinstance(
            exc, (ImportError, FileNotFoundError, RuntimeError, OSError)
        ):
            raise
        send("transcribing", "Using offline fallback…")
        mark(fallback_reason="recognizer_unavailable")
        start = perf_counter()
        raw, confidence = Vosk().recognize(pcm)
    mark(stt_ms=elapsed(start), stt_confidence=round(float(confidence), 3))
    text = normalize(raw)
    if text and _is_duplicate_transcript(text):
        mark(duplicate_suppressed=True)
        send("query", "")
        return
    import re
    sensitive = re.search(r"\b(delete|send|overwrite|rename|move|replace|share|close|shutdown|install|purchase)\b", text, re.I)
    review = needs_review(confidence, clipped) or (sensitive and confidence < 0.85)
    send("review" if text and review else "query", text)


def listen_for_stop(stop, notify, device=""):
    """Optional wake-mode interruption. Only a stop phrase can trigger an event."""
    import sounddevice as sd
    from vosk import KaldiRecognizer

    with MIC:
        if stop.is_set():
            return
        recognizer = KaldiRecognizer(model(), 16000)
        recognizer.SetGrammar('["jarvis stop","jarvis cancel","stop talking","stop speaking","[unk]"]')
        with sd.RawInputStream(
            samplerate=16000,
            channels=1,
            dtype="int16",
            blocksize=1280,
            device=int(device) if device else None,
        ) as stream:
            while not stop.is_set():
                audio, _ = stream.read(1280)
                if recognizer.AcceptWaveform(bytes(audio)):
                    text = json.loads(recognizer.Result()).get("text", "")
                    if text in ("jarvis stop", "jarvis cancel", "stop talking", "stop speaking"):
                        if not stop.is_set():
                            notify()
                        return
