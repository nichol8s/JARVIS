import math
import re
from collections import deque
from difflib import SequenceMatcher
from functools import lru_cache
from typing import Protocol

from config.settings import ROOT
from tools.local import APPS, SITES

ALIASES = {
    "nod pad": "notepad",
    "note pad": "notepad",
    "not pad": "notepad",
    "you tube": "youtube",
    "vs code": "vs code",
    "v s code": "vs code",
    "git hub": "github",
    "visual studio code": "vs code",
    "you too": "youtube",
    "anti gravity": "antigravity",
    "code x": "codex",
}


def normalize(raw):
    text = re.sub(r"^(?:hey )?jarvis[ ,]+", "", raw.strip(), flags=re.I).rstrip(" .?!")
    match = re.match(
        r"((?:(?:please|can you|could you) )?(?:open|launch|start|go to|search) )(.+)",
        text,
        re.I,
    )
    if match:
        parts = re.split(r"(,| (?:and|then|for|to) )", match[2], 1, flags=re.I)
        key = parts[0].lower().strip()
        best = ALIASES.get(key)
        if not best and match[1].lower().split()[-1] != "search":
            scores = sorted(
                (SequenceMatcher(None, key, k).ratio(), k)
                for k in (*APPS, *SITES, "settings")
            )
            if scores[-1][0] >= 0.86 and scores[-1][0] - scores[-2][0] > 0.09:
                best = scores[-1][1]
        if best:
            text = match[1] + best + "".join(parts[1:])
    text = re.sub(r"\bon you tube$", "on youtube", text, flags=re.I)
    return re.sub(
        r"\b(?:c p u|cp you|c\.p\.u\.) usage\b", "cpu usage", text, flags=re.I
    )


class STTProvider(Protocol):
    def recognize(self, pcm: bytes) -> tuple[str, float]: ...


@lru_cache(maxsize=1)
def load_whisper(name):
    from faster_whisper import WhisperModel

    path = ROOT / "data/models" / name
    if not (path / "model.bin").exists():
        raise FileNotFoundError(name)
    return WhisperModel(
        str(path),
        device="cpu",
        compute_type="int8",
        cpu_threads=4,
        local_files_only=True,
    )


class Whisper:
    def __init__(self, name="base.en"):
        self.engine = load_whisper(name)

    def recognize(self, pcm):
        import numpy as np

        samples = np.frombuffer(pcm, dtype="<i2").astype("float32") / 32768
        segments, _ = self.engine.transcribe(
            samples,
            language="en",
            beam_size=3,
            condition_on_previous_text=False,
            vad_filter=True,
            hotwords="JARVIS Notepad Calculator YouTube Brave Chrome Spotify VS Code Codex Antigravity GitHub Override CPU RAM Pokémon",
        )
        parts = list(segments)
        return "".join(s.text for s in parts).strip(), min(
            (math.exp(s.avg_logprob) * (1 - s.no_speech_prob) for s in parts),
            default=0.0,
        )


class Vosk:
    def __init__(self):
        from ui.voice import model
        from vosk import KaldiRecognizer

        self.rec = KaldiRecognizer(model(), 16000)
        self.rec.SetWords(True)

    def recognize(self, pcm):
        import json

        self.rec.AcceptWaveform(pcm)
        result = json.loads(self.rec.FinalResult())
        return result["text"], min(
            (w["conf"] for w in result.get("result", [])), default=0.0
        )


def needs_review(confidence, clipped):
    return clipped or confidence < 0.55


def capture(stream, send, stop):
    """80ms frames. Keep pre-roll, adapt to quiet background, end on silence."""
    pre = deque(maxlen=5)
    frames = []
    quiet = hits = 0
    noise = 65
    clipped = False
    for _ in range(450):
        if stop.is_set():
            return b"", False
        data, overflow = stream.read(1280)
        frame = bytes(data)
        samples = memoryview(frame).cast("h")
        rms = math.sqrt(sum(v * v for v in samples) / 1280)
        send("level", min(1.0, rms / 2800))
        clipped |= overflow or sum(abs(v) > 32700 for v in samples) > 10
        active = rms > max(110, noise * 2.6)
        if not frames:
            pre.append(frame)
            hits = hits + 1 if active else 0
            if not active:
                noise = 0.92 * noise + 0.08 * rms
            if hits >= 2:
                frames.extend(pre)
            elif _ >= 124:
                break
        else:
            frames.append(frame)
            quiet = 0 if active else quiet + 1
            if quiet >= 9:
                break
    return b"".join(frames), clipped or quiet < 9
