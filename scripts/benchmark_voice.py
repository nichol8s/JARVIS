"""Offline Windows voice benchmark. No microphone, speakers, files or tool execution."""

import json
from io import BytesIO
from threading import Event
from time import perf_counter

from win32com.client import Dispatch

from config.settings import ROOT
from core.metrics import elapsed, trace
from core.router import parse
from providers.speech import Vosk, Whisper, capture, normalize


def synthesize(text):
    speaker = Dispatch("SAPI.SpVoice")
    stream = Dispatch("SAPI.SpMemoryStream")
    stream.Format.Type = 18
    speaker.AudioOutputStream = stream
    speaker.Speak(text, 16)
    return bytes(stream.GetData())


class Recording:
    def __init__(self, data):
        self.audio = BytesIO(data)

    def read(self, frames):
        return self.audio.read(frames * 2).ljust(frames * 2, b"\0"), False


def main():
    prompts = [
        "Open calculator",
        "Open calculator",
        "Open Notepad",
        "Open Downloads",
        "Explain RAM in two sentences",
        "Open YouTube and search for Interstellar soundtrack",
    ]
    samples = [synthesize(p) for p in prompts]
    from types import SimpleNamespace

    from core.skills import interpret

    agent = SimpleNamespace(selected=None)

    def intent(text):
        normalized = text.casefold().strip().rstrip(".?!")
        return interpret(agent, normalized) or parse(normalized)

    rows = []
    for name, factory in (
        ("Vosk", Vosk),
        ("base.en", Whisper),
        ("small.en", lambda: Whisper("small.en")),
    ):
        for run, (prompt, sample) in enumerate(zip(prompts, samples, strict=True), 1):
            with trace() as row:
                start = perf_counter()
                recognizer = factory()
                row.update(engine=name, run=run, stt_ready_ms=elapsed(start))
                incremental = factory is Vosk
                pcm, clipped = capture(
                    Recording(sample),
                    lambda *_: None,
                    Event(),
                    recognizer if incremental else None,
                )
                start = perf_counter()
                raw, confidence = recognizer.recognize(b"" if incremental else pcm)
                row.update(
                    stt_ms=elapsed(start), clipped=clipped, confidence=confidence
                )
                start = perf_counter()
                transcript = normalize(raw)
                row["exact"] = transcript.lower().strip(".!?") == prompt.lower()
                expected = intent(prompt)
                row["correct"] = (
                    intent(transcript) == expected if expected else row["exact"]
                )
                row["review"] = clipped or confidence < 0.55
                row["routing_ms"] = elapsed(start)
                start = perf_counter()
                synthesize("Opening calculator.")
                row["tts_synthesis_ms"] = elapsed(start)
            print(row, flush=True)
            rows.append(row)
            (ROOT / "data" / "voice-normalized.json").write_text(
                json.dumps(rows, indent=2), encoding="utf8"
            )


if __name__ == "__main__":
    main()
