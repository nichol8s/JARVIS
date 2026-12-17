"""Check real input and local speech output without executing recognized commands."""

import sys
from pathlib import Path
from threading import Event

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ui.voice import listen, Sapi

stop = Event()
seen = set()


def capture(kind, value=None):
    seen.add(kind)
    if kind == "level":
        stop.set()


listen(capture, stop, engine="Whisper")
assert {"listening", "level"} <= seen
print("Microphone frame PASS")
stop.clear()
Sapi().speak("Jarvis is ready.", capture, stop)
assert {"speaking", "spoken"} <= seen
print("Speech playback PASS")
