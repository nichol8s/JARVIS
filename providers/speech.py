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
    "cal culator": "calculator",
    "calculater": "calculator",
    "calc": "calculator",
    "down loads": "downloads",
    "download": "downloads",
    "crome": "chrome",
    "google crome": "chrome",
    "brayv": "brave",
    "screen shot": "screenshot",
    "a i": "artificial intelligence",
}


def release_speech_caches() -> None:
    """Reclaim cached Whisper CPU memory before heavy Ollama/vision loads."""
    import gc

    load_whisper.cache_clear()
    gc.collect()


_NUMBER_WORDS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4,
    "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
    "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
    "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19,
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
    "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
}


def _replace_spoken_numbers(text: str) -> str:
    """Convert simple spoken English integers (0-99) from Vosk into digits for math commands."""
    if not re.search(r"\b(multiply|divide|plus|minus|times|add|subtract|calculate|compute)\b", text, re.I):
        return text
    tokens = text.split()
    out = []
    i = 0
    while i < len(tokens):
        low = tokens[i].lower().strip(".,?!")
        val = _NUMBER_WORDS.get(low)
        if val is not None:
            if val >= 20 and i + 1 < len(tokens):
                nxt = _NUMBER_WORDS.get(tokens[i + 1].lower().strip(".,?!"))
                if nxt is not None and 0 < nxt < 10:
                    out.append(str(val + nxt))
                    i += 2
                    continue
            out.append(str(val))
        else:
            out.append(tokens[i])
        i += 1
    return " ".join(out)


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
    text = re.sub(
        r"\b(?:c p u|cp you|c\.p\.u\.) usage\b", "cpu usage", text, flags=re.I
    )
    return _replace_spoken_numbers(text)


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
    HOTWORDS = (
        "JARVIS Notepad Calculator YouTube Brave Chrome Edge Spotify VS Code "
        "Codex Antigravity GitHub Downloads Desktop Settings Override Overdrive "
        "CPU RAM GPU VRAM screen screenshot error button click guide preview action "
        "artificial intelligence transformer neural network Interstellar PDF Word Excel PowerPoint"
    )

    def __init__(self, name="base.en"):
        self.engine = load_whisper(name)

    @staticmethod
    def score_segments(parts) -> float:
        """Duration-weighted spoken confidence avoiding false drops from silent tails."""
        if not parts:
            return 0.0
        voiced = [
            s for s in parts
            if (getattr(s, "text", "") or "").strip()
            and float(getattr(s, "no_speech_prob", 0.0)) < 0.78
        ]
        if not voiced:
            voiced = list(parts)
        total_w = 0.0
        weighted = 0.0
        for s in voiced:
            start = float(getattr(s, "start", 0.0) or 0.0)
            end = float(getattr(s, "end", start + 0.5) or (start + 0.5))
            dur = max(0.25, end - start)
            prob = math.exp(max(-5.0, min(0.0, float(getattr(s, "avg_logprob", -1.0)))))
            speech_p = max(0.0, min(1.0, 1.0 - float(getattr(s, "no_speech_prob", 0.0))))
            seg_conf = prob * (0.35 + 0.65 * speech_p)
            weighted += seg_conf * dur
            total_w += dur
        return round(weighted / total_w, 4) if total_w > 0 else 0.0

    def recognize(self, pcm):
        import numpy as np

        samples = np.frombuffer(pcm, dtype="<i2").astype("float32") / 32768
        segments, _ = self.engine.transcribe(
            samples,
            language="en",
            beam_size=3,
            condition_on_previous_text=False,
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 420, "speech_pad_ms": 180},
            hotwords=self.HOTWORDS,
        )
        parts = list(segments)
        return "".join(s.text for s in parts).strip(), self.score_segments(parts)


class Vosk:
    def __init__(self):
        from ui.voice import model
        from vosk import KaldiRecognizer

        self.rec = KaldiRecognizer(model(), 16000)
        self.rec.SetWords(True)

    def recognize(self, pcm):
        import json

        if pcm:
            self.rec.AcceptWaveform(pcm)
        result = json.loads(self.rec.FinalResult())
        return result["text"], min(
            (w["conf"] for w in result.get("result", [])), default=0.0
        )


def needs_review(confidence, clipped):
    return clipped or confidence < 0.55


def capture(stream, send, stop, recognizer=None, endpoint_frames=9):
    """80ms frames. Keep pre-roll, adapt to quiet background, escape steady fan noise, end on silence."""
    from time import perf_counter
    from core.metrics import elapsed, mark
    start = last_active = perf_counter()
    if endpoint_frames not in (6, 9, 12):
        endpoint_frames = 9
    pre = deque(maxlen=5)
    frames = []
    quiet = hits = steady = 0
    noise = 65.0
    peak_rms = 0.0
    steady_lo = steady_hi = 0.0
    clipped = False
    escaped = False
    for _ in range(450):
        if stop.is_set():
            return b"", False
        data, overflow = stream.read(1280)
        frame = bytes(data)
        samples = memoryview(frame).cast("h")
        rms = math.sqrt(sum(v * v for v in samples) / 1280)
        send("level", min(1.0, rms / 2800))
        clipped |= bool(overflow) or sum(abs(v) > 32700 for v in samples) > 16
        active = rms > max(110.0, noise * 2.5)
        if not frames:
            pre.append(frame)
            hits = hits + 1 if active else 0
            if not active:
                noise = 0.92 * noise + 0.08 * rms
            if hits >= 2:
                frames.extend(pre)
                peak_rms = max(rms, 1.0)
                mark(vad_ms=elapsed(start))
                last_active = perf_counter()
                if recognizer:
                    recognizer.rec.AcceptWaveform(b"".join(pre))
            elif _ >= 124:
                break
        else:
            frames.append(frame)
            if active:
                last_active = perf_counter()
                peak_rms = max(peak_rms, rms)
                # Freefall-inspired steady-noise escape: laptop fan hum far below peak speech
                # should not hold the utterance open or falsely mark the recording clipped.
                if rms < peak_rms * 0.35:
                    lo = min(steady_lo, rms) if steady else rms
                    hi = max(steady_hi, rms) if steady else rms
                    if steady and (hi - lo) <= max(90.0, peak_rms * 0.14):
                        steady_lo, steady_hi = lo, hi
                        steady += 1
                    else:
                        steady_lo = steady_hi = rms
                        steady = 1
                else:
                    steady = 0
            else:
                steady = 0
            if recognizer:
                import json
                recognizer.rec.AcceptWaveform(frame)
                if len(frames) % 4 == 0:
                    send("partial", json.loads(recognizer.rec.PartialResult()).get("partial", ""))
            quiet = 0 if active else quiet + 1
            if quiet >= endpoint_frames or steady >= 9:
                escaped = steady >= 9
                break
    mark(
        recording_ms=elapsed(start),
        endpoint_ms=elapsed(last_active) if frames else None,
        vad_noise_escape=escaped,
    )
    # Treat clean silence or steady-noise escape as complete; only real PCM clipping/overflow
    # (or truncated buffer) triggers review.
    return b"".join(frames), clipped
