"""Fixed synthetic samples only. No microphone or disk recordings."""

from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from win32com.client import Dispatch
from providers.speech import Whisper, normalize

start = time.monotonic()
engine = Whisper(sys.argv[1] if len(sys.argv) > 1 else "base.en")
print("Load", round(time.monotonic() - start, 2))
for phrase in [
    "Open Notepad",
    "Open YouTube",
    "Open YouTube and search Pokemon",
    "Search YouTube for Interstellar soundtrack",
    "Open Spotify",
    "What's my CPU usage?",
    "How much RAM am I using?",
    "Open Brave and search Google for Python tutorials",
]:
    speaker = Dispatch("SAPI.SpVoice")
    audio = Dispatch("SAPI.SpMemoryStream")
    audio.Format.Type = 18
    speaker.AudioOutputStream = audio
    speaker.Speak(phrase, 16)
    start = time.monotonic()
    raw, score = engine.recognize(bytes(8000) + bytes(audio.GetData()) + bytes(32000))
    print(
        round(time.monotonic() - start, 2),
        round(score, 2),
        raw,
        "=>",
        normalize(raw),
        flush=True,
    )
