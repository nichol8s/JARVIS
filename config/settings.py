import os
import re
from dataclasses import dataclass
from pathlib import Path

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PROMPT = (
    "You are JARVIS, a calm, sharp, concise personal assistant. "
    "Reply briefly in 1 or 2 natural sentences by default unless the user explicitly asks for detail. "
    "Never add filler like 'Let me know if you need further assistance' or repeat the question. "
    "Answer directly. You can only provide text. Never claim to have performed "
    "an action. The application handles supported commands separately."
)


@dataclass(frozen=True)
class Settings:
    model: str
    host: str
    history: int
    browser: str
    debug: bool
    prompt: str


NORMAL_MODEL = "qwen3:8b"
VISION_MODEL = "qwen3.5:9b"
FAST_MODEL = "qwen3:4b"
DEEP_MODEL = "nikspence/inkling-2-mini:q2_k"


def load(path: Path = ROOT / ".env") -> Settings:
    env = {**dotenv_values(path, interpolate=False), **os.environ}

    def read(key: str, default: str) -> str:
        return (env.get(key, default) or "").strip()

    if read("JARVIS_PROVIDER", "ollama").lower() != "ollama":
        raise ValueError("Only JARVIS_PROVIDER=ollama is supported.")
    model = read("JARVIS_MODEL", NORMAL_MODEL)
    if not re.fullmatch(r"[A-Za-z0-9][\w.-]*(?:/[\w.-]+)*(?::[\w.-]+)?", model):
        raise ValueError("Invalid JARVIS_MODEL.")
    host = read("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/")
    match = re.fullmatch(r"(?:http://)?(?:localhost|127\.0\.0\.1)(?::([0-9]{1,5}))?", host)
    if not match or not 1 <= (port := int(match[1] or 11434)) <= 65535:
        raise ValueError("Use a loopback OLLAMA_HOST such as http://127.0.0.1:11434.")
    history = read("JARVIS_HISTORY", "6")
    if not re.fullmatch(r"[1-9]|1[0-9]|20", history):
        raise ValueError("JARVIS_HISTORY must be 1 to 20.")
    browser = read("JARVIS_BROWSER", "default").lower()
    if browser not in {"default", "brave", "chrome", "edge"}:
        raise ValueError("Choose default, brave, chrome or edge for JARVIS_BROWSER.")
    debug = read("JARVIS_DEBUG", "false").lower()
    if debug not in {"true", "false"}:
        raise ValueError("JARVIS_DEBUG must be true or false.")
    return Settings(model, f"http://127.0.0.1:{port}", int(history), browser,
                    debug == "true", read("JARVIS_PROMPT", DEFAULT_PROMPT) or DEFAULT_PROMPT)
