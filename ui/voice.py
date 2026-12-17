"""Local recognition and Windows SAPI. Audio is never written to disk."""

import json
from functools import lru_cache
from threading import Lock
from typing import Protocol

from config.settings import ROOT
from providers.tts import SapiTTS, TTSProvider

MODEL = ROOT / "data/models/vosk-model-small-en-us-0.15"
MIC = Lock()
Sapi = SapiTTS


@lru_cache(maxsize=1)
def model():
    import vosk

    vosk.SetLogLevel(-1)
    return vosk.Model(str(MODEL))


from providers.speech import Whisper, Vosk, capture, needs_review, normalize


def listen(send, stop, device="", wake=False, engine="Whisper", quality="base.en"):
    import sounddevice as sd
    from vosk import KaldiRecognizer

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
            device=int(device) if device else None,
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
            pcm, clipped = capture(stream, send, stop)
    if stop.is_set():
        return
    send("transcribing", "Transcribing…")
    if not pcm:
        send("query", "")
        return
    try:
        provider = Whisper(quality) if engine == "Whisper" else Vosk()
        raw, confidence = provider.recognize(pcm)
    except (ImportError, FileNotFoundError, RuntimeError, OSError):
        send("transcribing", "Using offline fallback…")
        raw, confidence = Vosk().recognize(pcm)
    text = normalize(raw)
    send("review" if text and needs_review(confidence, clipped) else "query", text)


def listen_for_stop(stop, notify, device=""):
    """Optional wake-mode interruption. Only a stop phrase can trigger an event."""
    import sounddevice as sd
    from vosk import KaldiRecognizer

    with MIC:
        if stop.is_set():
            return
        recognizer = KaldiRecognizer(model(), 16000)
        recognizer.SetGrammar('["jarvis stop","jarvis cancel","[unk]"]')
        with sd.RawInputStream(
            samplerate=16000,
            channels=1,
            dtype="int16",
            device=int(device) if device else None,
        ) as stream:
            while not stop.is_set():
                audio, _ = stream.read(1280)
                if recognizer.AcceptWaveform(bytes(audio)):
                    text = json.loads(recognizer.Result()).get("text", "")
                    if text in ("jarvis stop", "jarvis cancel"):
                        if not stop.is_set():
                            notify()
                        return
