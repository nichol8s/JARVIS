"""Exercise the application backend on synthetic prompts. Writes two new Desktop PDFs."""

import json
from threading import Event
from time import perf_counter, time_ns

from config.settings import ROOT, load
from core.assistant import Assistant
from core.metrics import elapsed, trace
from providers.base import ProviderError
from providers.models import ProviderManager
from providers.ollama import Ollama
from ui.preferences import Preferences

SHORT = "Explain RAM in two sentences."
MEDIUM = "Explain how transformer neural networks work in approximately 250 words. Cover tokens, embeddings, self-attention and the output layer. Do not create any files."
LONG = "Explain transformer neural networks in approximately 1,000 words. Include architecture, tokenization, embeddings, positional encoding, self-attention, multi-head attention, feed-forward networks, training, inference, limitations and a practical example. Do not create any files."
COMBINED = "Explain transformer neural networks in detail, approximately 1,000 words, and create a PDF containing the complete explanation. Save it to my Desktop and show me the file."


def main():
    settings = load()
    api = ProviderManager(settings.host)
    if api.info("/api/ps")["models"]:
        raise SystemExit("Start with an idle server.")
    path = ROOT / "data" / f"workflow-{time_ns()}.json"
    print(path, flush=True)
    rows = []
    for key, prompt in [
        ("short", SHORT),
        ("short", SHORT),
        ("short", SHORT),
        ("capital", "What is the capital of Japan? Answer in one word."),
        ("network", "What is a neural network? Answer in 50 words."),
        ("python", "What does Python x[::-1] do?"),
        ("date", "Extract the date: Our meeting is scheduled for May 12."),
        ("medium", MEDIUM),
        ("export", "Save this answer as a PDF."),
        ("combined", COMBINED),
        ("long", LONG),
    ]:
        if key != "export":
            stop = Event()
            app = Assistant(
                settings, Ollama(settings.host, settings.model, stop.is_set)
            )
            app.agent.prefs = Preferences.read()
            app.agent.prefs.memory_enabled = False
            app.agent.ask = lambda *_: "deny"
        elif rows[-1].get("error"):
            continue
        with trace() as row:
            row["case"] = key
            start = perf_counter()
            parts = []
            try:
                for part in app.reply(
                    prompt, stop=stop, allow_launch=app.agent.prefs.launch
                ):
                    if part.strip():
                        row.setdefault("useful_ms", elapsed(start))
                    parts.append(part)
                text = "".join(parts)
                row.update(words=len(text.split()), chunks=len(parts))
                if not text or (
                    key in ("export", "combined") and not app.agent.last_artifact
                ):
                    row["error"] = "MissingResult"
                if app.agent.last_artifact:
                    info = app.agent.last_artifact
                    row.update(file=info["name"], size=info["size"])
                if key in ("medium", "long", "combined"):
                    row["coverage"] = {
                        k: k in text.lower()
                        for k in ("token", "embedding", "attention", "output")
                    }
                else:
                    if key != "export":
                        print(key, text[:135].encode("ascii", "replace"), flush=True)
            except (ProviderError, OSError, ValueError, RuntimeError) as exc:
                row["error"] = type(exc).__name__
        rows.append(row)
        path.write_text(json.dumps(rows, indent=2), encoding="utf8")
        print(
            key,
            row.get("model"),
            row.get("useful_ms"),
            row["total_request_ms"],
            row.get("error"),
            flush=True,
        )
        if key == "date":
            for m in api.info("/api/ps")["models"]:
                if m["name"] == row.get("model"):
                    api.info(
                        "/api/generate",
                        {"model": m["name"], "keep_alive": 0, "stream": False},
                    )


if __name__ == "__main__":
    main()
