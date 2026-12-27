"""Run from repository root with python -m scripts.benchmark_routes."""

import argparse
import json
from statistics import median
from threading import Event
from time import perf_counter

from config.settings import ROOT, load
from core.metrics import elapsed, trace
from core.router import parse
from providers.lifecycle import engine
from providers.models import ModelRouter, ProviderManager
from providers.ollama import Ollama
from ui.preferences import Preferences


def main():
    flags = argparse.ArgumentParser()
    for key in ("live", "overdrive", "voice", "calculator"):
        flags.add_argument("--" + key, action="store_true")
    flags.add_argument("--only", choices=["fast", "normal", "deep"])
    flags.add_argument(
        "--timeout",
        type=float,
        default=180,
        help="Per-generation benchmark deadline in seconds",
    )
    args = flags.parse_args()
    settings = load()
    prefs = Preferences()
    api = ProviderManager(settings.host)
    report = ROOT / "data" / ("route-" + (args.only or "report") + ".json")
    report.parent.mkdir(exist_ok=True)
    rows = []

    def save(row):
        rows.append(row)
        print(row, flush=True)
        report.write_text(json.dumps(rows, indent=2), encoding="utf8")

    samples = []
    for _ in range(1000):
        start = perf_counter()
        plan = parse("Open calculator.")
        samples.append((perf_counter() - start) * 1000)
        assert plan[0]["tool"] == "open_application"
    save(
        {
            "route": "direct",
            "median_parse_ms": median(samples),
            "p95_ms": sorted(samples)[949],
        }
    )
    if args.calculator:
        from core.assistant import Assistant

        with trace() as row:
            assistant = Assistant(settings, api.client)
            answer = "".join(assistant.reply("Open calculator."))
            row["answer"] = answer
        save(row)
    if args.voice:
        from providers.tts import SapiTTS
        from ui.voice import listen

        with trace() as row:

            def send(kind, value=None):
                if kind in ("query", "review"):
                    row["recognized_command"] = bool(value and parse(value))

            listen(send, Event())
            SapiTTS().speak("Voice test complete.", send, Event())
        save(row)
    if not args.live:
        return
    if api.info("/api/ps")["models"]:
        raise SystemExit("Run with an idle Ollama server.")
    for prompt in [
        "Extract the date: meet on May 12.",
        "Explain this Python function in one sentence: def f(x): return x[::-1]",
        "Diagnose a lost wakeup in a Python async producer consumer queue and show a concise fix.",
    ]:
        deep = prompt.startswith("Diagnose")
        kind = "deep" if deep else "fast" if ModelRouter.light(prompt) else "normal"
        if args.only and kind != args.only:
            continue
        if deep:
            if not args.overdrive:
                break
            start = perf_counter()
            engine.begin()
            engine.switch(api, prefs, settings.model)
            save(
                {
                    "state": engine.state,
                    "activation_ms": elapsed(start),
                    "error": engine.error,
                }
            )
            if engine.state != "READY":
                break
        route = ModelRouter.route(prefs, settings.model, prompt)
        client = Ollama(settings.host, route.selected_model)
        client.keep_alive = "2m"
        try:
            for run in (1, 2):
                with trace() as row:
                    row["run"] = run
                    start = perf_counter()
                    client.cancelled = lambda: elapsed(start) > args.timeout * 1000
                    try:
                        parts = []
                        for part in client.stream(
                            [{"role": "user", "content": prompt}]
                        ):
                            row.setdefault("first_visible_ms", elapsed(start))
                            parts.append(part)
                        if client.cancelled():
                            row["error"] = "deadline"
                        row["characters"] = len("".join(parts))
                        if kind == "fast":
                            row["correct"] = (
                                "may 12" in "".join(parts).lower()
                                and row["characters"] < 40
                            )
                    except Exception as exc:
                        row["error"] = type(exc).__name__
                save(row)
                if "error" in row:
                    break
        finally:
            if deep and engine.owned:
                engine.begin()
                engine.switch(api, prefs, settings.model)
                save({"state": engine.state})
            elif not deep:
                api.info(
                    "/api/generate",
                    {"model": client.model, "stream": False, "keep_alive": 0},
                )


if __name__ == "__main__":
    main()
