"""Text-to-speech providers (Windows SAPI offline, OpenAI, ElevenLabs) and speech formatting."""

from __future__ import annotations

import json
import logging
import os
import re
from threading import Event
from typing import Protocol
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

LOG = logging.getLogger("TTS")

AURORA_INSTRUCTIONS = (
    "Speak in a warm, calm, confident, slightly deep, clear, conversational, "
    "and restrained tone. Natural pacing, neither robotic nor theatrical."
)

OPENAI_VOICES = [
    "cedar",
    "marin",
    "ash",
    "onyx",
    "sage",
    "coral",
    "verse",
    "ballad",
    "alloy",
    "echo",
    "fable",
    "nova",
    "shimmer",
]

ELEVENLABS_DEFAULT_VOICE = "JBFqnCBsd6RMkjVDRZzb"  # George (warm, calm, clear)


class TTSProvider(Protocol):
    def speak(self, text: str, send, stop: Event) -> None: ...


def prepare_speech(text: str, summaries_only: bool = False) -> str:
    """Convert rich display markdown into natural, listenable spoken text."""
    if not text:
        return ""
    cleaned = text
    # Replace fenced code blocks with a concise spoken cue
    cleaned = re.sub(r"```[\s\S]*?```", " Code example omitted. ", cleaned)
    # Replace markdown tables (3+ consecutive pipe lines)
    cleaned = re.sub(r"(?:^\|.*\|\s*$\n?){3,}", " Table omitted. ", cleaned, flags=re.MULTILINE)
    # Strip markdown links [label](url) -> label
    cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", cleaned)
    # Replace raw URLs with their host or "link" unless very short
    cleaned = re.sub(
        r"https?://([^\s/]+)[^\s]*",
        lambda m: m.group(1).removeprefix("www."),
        cleaned,
    )
    # Strip markdown headings, bold/italic, inline code, blockquotes, list bullets
    cleaned = re.sub(r"^\s{0,3}#{1,6}\s+", "", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"^\s*[-*+•]\s+", "", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"^\s*>\s*", "", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"[*_`~]+", "", cleaned)
    # Natural symbol/abbreviation expansion
    cleaned = cleaned.replace("·", ", ").replace("—", ", ").replace("→", " to ")
    cleaned = re.sub(r"\s*&\s*", " and ", cleaned)
    cleaned = re.sub(r"\be\.g\.", "for example", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\bi\.e\.", "that is", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()

    if summaries_only:
        sentences = re.split(r"(?<=[.!?])\s+", cleaned)
        picked = []
        total = 0
        for sent in sentences:
            if not sent:
                continue
            if picked and total + len(sent) > 320:
                break
            picked.append(sent)
            total += len(sent) + 1
            if len(picked) >= 3:
                break
        if picked:
            return " ".join(picked)
        return cleaned[:320].rsplit(" ", 1)[0] + "."
    return cleaned


class SapiTTS:
    def __init__(self, voice: str = "", speaker: str = "", rate: int = 0, volume: int = 90):
        self.rate = rate
        self.volume = volume
        self.voice = voice
        self.speaker = speaker

    def speak(self, text: str, send, stop: Event) -> None:
        import pythoncom
        from win32com.client import Dispatch

        pythoncom.CoInitialize()
        try:
            synth = Dispatch("SAPI.SpVoice")
            for v in synth.GetVoices():
                if v.GetDescription() == self.voice:
                    synth.Voice = v
            for device in synth.GetAudioOutputs():
                if device.GetDescription() == self.speaker:
                    synth.AudioOutput = device
            if stop.is_set():
                return
            synth.Rate = self.rate
            synth.Volume = self.volume
            synth.Speak(text, 1 | 16)  # async, plain text only
            send("speaking", text)
            while not synth.WaitUntilDone(40):
                if stop.is_set():
                    synth.Speak("", 3)
                    return
            send("spoken", text)
        finally:
            pythoncom.CoUninitialize()


def _stream_pcm(response, samplerate: int, text: str, send, stop: Event, volume: int = 90) -> None:
    import numpy as np
    import sounddevice as sd

    first = True
    scale = max(0.0, min(1.0, volume / 100.0))
    carry = b""
    with sd.RawOutputStream(samplerate=samplerate, channels=1, dtype="int16") as out:
        while not stop.is_set():
            chunk = response.read(4096)
            if not chunk:
                break
            data = carry + chunk
            even = len(data) - (len(data) % 2)
            carry = data[even:]
            if even <= 0:
                continue
            buf = data[:even]
            if scale < 0.99:
                arr = np.frombuffer(buf, dtype="<i2").astype(np.float32) * scale
                buf = np.clip(arr, -32768, 32767).astype("<i2").tobytes()
            if stop.is_set():
                return
            out.write(buf)
            if first:
                send("speaking", text)
                first = False
    if not stop.is_set():
        send("spoken", text)


class OpenAITTS:
    def __init__(
        self,
        voice: str = "cedar",
        speed: float = 1.0,
        instructions: str = AURORA_INSTRUCTIONS,
        volume: int = 90,
        api_key: str | None = None,
    ):
        self.voice = voice if voice in OPENAI_VOICES else "cedar"
        self.speed = max(0.25, min(2.0, float(speed)))
        self.instructions = instructions
        self.volume = volume
        self.api_key = api_key if api_key is not None else os.environ.get("OPENAI_API_KEY", "").strip()

    @property
    def available(self) -> bool:
        return bool(self.api_key)

    def speak(self, text: str, send, stop: Event) -> None:
        if not self.api_key:
            raise RuntimeError("OPENAI_API_KEY is not configured.")
        payload = json.dumps(
            {
                "model": "gpt-4o-mini-tts",
                "voice": self.voice,
                "input": text[:4096],
                "instructions": self.instructions,
                "response_format": "pcm",
                "speed": self.speed,
            }
        ).encode("utf-8")
        req = Request(
            "https://api.openai.com/v1/audio/speech",
            data=payload,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        with urlopen(req, timeout=20) as response:
            _stream_pcm(response, 24000, text, send, stop, self.volume)


class ElevenLabsTTS:
    def __init__(
        self,
        voice_id: str = ELEVENLABS_DEFAULT_VOICE,
        model_id: str = "eleven_flash_v2_5",
        stability: float = 0.55,
        similarity: float = 0.78,
        style: float = 0.15,
        speed: float = 1.0,
        latency_tier: int = 2,
        volume: int = 90,
        api_key: str | None = None,
    ):
        self.voice_id = voice_id or ELEVENLABS_DEFAULT_VOICE
        self.model_id = model_id or "eleven_flash_v2_5"
        self.stability = max(0.0, min(1.0, float(stability)))
        self.similarity = max(0.0, min(1.0, float(similarity)))
        self.style = max(0.0, min(1.0, float(style)))
        self.speed = max(0.7, min(1.2, float(speed)))
        self.latency_tier = max(0, min(4, int(latency_tier)))
        self.volume = volume
        self.api_key = api_key if api_key is not None else os.environ.get("ELEVENLABS_API_KEY", "").strip()

    @property
    def available(self) -> bool:
        return bool(self.api_key)

    def speak(self, text: str, send, stop: Event) -> None:
        if not self.api_key:
            raise RuntimeError("ELEVENLABS_API_KEY is not configured.")
        url = (
            f"https://api.elevenlabs.io/v1/text-to-speech/{self.voice_id}/stream"
            f"?output_format=pcm_24000&optimize_streaming_latency={self.latency_tier}"
        )
        payload = json.dumps(
            {
                "text": text[:4096],
                "model_id": self.model_id,
                "voice_settings": {
                    "stability": self.stability,
                    "similarity_boost": self.similarity,
                    "style": self.style,
                    "use_speaker_boost": True,
                    "speed": self.speed,
                },
            }
        ).encode("utf-8")
        req = Request(
            url,
            data=payload,
            headers={
                "xi-api-key": self.api_key,
                "Content-Type": "application/json",
            },
            method="POST",
        )
        with urlopen(req, timeout=20) as response:
            _stream_pcm(response, 24000, text, send, stop, self.volume)


class FallbackTTS:
    """Tries primary provider(s) and falls back cleanly to offline Windows SAPI."""

    def __init__(self, primary: TTSProvider | None, fallback: TTSProvider):
        self.primary = primary
        self.fallback = fallback

    def speak(self, text: str, send, stop: Event) -> None:
        if self.primary is not None:
            try:
                self.primary.speak(text, send, stop)
                return
            except (RuntimeError, OSError, HTTPError, URLError, ValueError) as exc:
                LOG.warning("primary_tts_fallback type=%s", type(exc).__name__)
        if not stop.is_set():
            self.fallback.speak(text, send, stop)


def provider_status() -> dict[str, str]:
    return {
        "Windows": "Available (offline)",
        "OpenAI": "Configured" if os.environ.get("OPENAI_API_KEY", "").strip() else "API key required (OPENAI_API_KEY)",
        "ElevenLabs": "Configured" if os.environ.get("ELEVENLABS_API_KEY", "").strip() else "API key required (ELEVENLABS_API_KEY)",
    }


def create_tts(prefs) -> TTSProvider:
    offline = SapiTTS(
        getattr(prefs, "voice", ""),
        getattr(prefs, "speaker", ""),
        getattr(prefs, "rate", 0),
        getattr(prefs, "volume", 90),
    )
    mode = getattr(prefs, "tts_provider", "Auto")
    if mode in ("Offline", "Windows"):
        return offline
    speed = getattr(prefs, "tts_speed", 1.0)
    volume = getattr(prefs, "volume", 90)
    el_key = os.environ.get("ELEVENLABS_API_KEY", "").strip()
    oa_key = os.environ.get("OPENAI_API_KEY", "").strip()
    expressiveness = getattr(prefs, "tts_expressiveness", 50) / 100.0

    def make_el() -> ElevenLabsTTS:
        return ElevenLabsTTS(
            voice_id=getattr(prefs, "elevenlabs_voice", "") or ELEVENLABS_DEFAULT_VOICE,
            model_id=getattr(prefs, "elevenlabs_model", "") or "eleven_flash_v2_5",
            stability=max(0.25, min(0.85, 0.75 - expressiveness * 0.45)),
            similarity=0.78,
            style=round(expressiveness * 0.35, 2),
            speed=speed,
            volume=volume,
            api_key=el_key,
        )

    def make_oa() -> OpenAITTS:
        return OpenAITTS(
            voice=getattr(prefs, "openai_voice", "") or "cedar",
            speed=speed,
            volume=volume,
            api_key=oa_key,
        )

    primary: TTSProvider | None = None
    if mode == "ElevenLabs":
        primary = make_el()
    elif mode == "OpenAI":
        primary = make_oa()
    elif mode in ("Auto", "Premium Online"):
        if el_key:
            primary = make_el()
        elif oa_key:
            primary = make_oa()
    return FallbackTTS(primary, offline)
