"""Recognize known SAPI samples entirely in memory, without dispatching tools."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from vosk import KaldiRecognizer
from win32com.client import Dispatch
from ui.voice import model, normalize

for command in (
    "open notepad",
    "open youtube",
    "what is my current cpu usage",
    "jarvis",
):
    speaker = Dispatch("SAPI.SpVoice")
    stream = Dispatch("SAPI.SpMemoryStream")
    stream.Format.Type = 18  # SAFT16kHz16BitMono
    speaker.AudioOutputStream = stream
    speaker.Speak(command, 16)
    rec = KaldiRecognizer(model(), 16000)
    if command == "jarvis":
        rec.SetGrammar('["jarvis", "[unk]"]')
    rec.AcceptWaveform(bytes(stream.GetData()))
    result = normalize(json.loads(rec.FinalResult())["text"])
    print(command, "->", result)
