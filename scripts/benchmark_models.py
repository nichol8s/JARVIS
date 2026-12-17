"""Profile installed models only. Never installs models or executes predicted actions."""

import json
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import psutil

from config.settings import load
from providers.base import ProviderError
from providers.models import RESULTS, ProviderManager, profiles
from providers.ollama import Ollama

CASES = [
    ("Open YouTube and search Pokemon.", ["youtube_search"]),
    ("Find my resume and summarize it.", ["find_file", "summarize"]),
    ("If Notepad is open, focus it; otherwise open it. It is open.", ["focus"]),
    ("What's my CPU usage and how much RAM is available?", ["cpu", "ram"]),
    ("A task lasts 13 minutes starting 9:55. Output the end time as HH:MM.", ["10:08"]),
]


def unload_others(manager, keep):
    client = Ollama(manager.host, "")
    for loaded in manager.info("/api/ps").get("models", []):
        other = loaded.get("name")
        if other and other != keep:
            with client.request("/api/chat", {"model": other, "keep_alive": 0}):
                pass
            time.sleep(0.5)


def benchmark(manager, name):
    client = Ollama(manager.host, name)
    warm = any(m["name"] == name for m in manager.info("/api/ps")["models"])
    if not warm:
        unload_others(manager, name)
    start_ram = psutil.virtual_memory().available
    if not warm and start_ram < 2 * 1024**3:
        print("Deferred cold load due to limited available RAM", name, flush=True)
        return None
    print("Testing", name, "warm" if warm else "cold", flush=True)
    times = []
    rates = []
    passed = []
    startup = 0
    free = start_ram
    for i, (text, expected) in enumerate(CASES):
        if psutil.virtual_memory().available < 400 * 1024**2:
            print("Stopped due to memory pressure", flush=True)
            return None
        start = time.monotonic()
        body = {
            "model": name,
            "stream": True,
            "format": {
                "type": "object",
                "properties": {
                    "actions": {"type": "array", "items": {"type": "string"}}
                },
                "required": ["actions"],
            },
            "messages": [
                {
                    "role": "system",
                    "content": "Keep reasoning brief, under 80 words. Return ordered actions in JSON key actions. Choose from focus, open, cpu, ram, find_file, summarize, youtube_search. For arithmetic instead put just the answer string in actions.",
                },
                {"role": "user", "content": text},
            ],
            "options": {"temperature": 0, "num_ctx": 4096, "num_predict": 3072},
        }
        if name.startswith("qwen3:"):
            body["think"] = True
        result = ""
        with client.request("/api/chat", body) as response:
            for line in response:
                event = json.loads(line)
                value = event.get("message", {}).get("content", "")
                if not result and value:
                    times.append(time.monotonic() - start)
                result += value
                if event.get("done"):
                    if i == 0:
                        startup = event.get("load_duration", 0) / 1e9
                    rates.append(
                        event.get("eval_count", 0)
                        * 1e9
                        / max(1, event.get("eval_duration", 1))
                    )
        try:
            passed.append(json.loads(result) == {"actions": expected})
        except ValueError:
            passed.append(False)
        free = min(free, psutil.virtual_memory().available)
        print(i + 1, passed[-1], round(time.monotonic() - start, 2), flush=True)
    return dict(
        model=name,
        warm=warm,
        load=round(startup, 3),
        latency=round(statistics.median(times), 3) if times else None,
        tps=round(statistics.mean(rates), 2) if rates else 0,
        score=sum(passed),
        checks=passed,
        ram_delta_mib=round((start_ram - free) / 2**20),
    )


if __name__ == "__main__":
    manager = ProviderManager(load().host)
    rows = []
    for name in manager.installed():
        if name.endswith("-cloud") or ":cloud" in name:
            continue
        try:
            if manager.capabilities(name).supports_text:
                row = benchmark(manager, name)
                if row:
                    rows.append(row)
                    print(row, flush=True)
        except ProviderError as exc:
            print(exc)
    if rows:
        merged = {}
        if RESULTS.exists():
            try:
                for prev in json.loads(RESULTS.read_text("utf8")):
                    if isinstance(prev, dict) and "model" in prev:
                        merged[prev["model"]] = prev
            except (OSError, ValueError):
                pass
        for row in rows:
            merged[row["model"]] = row
        combined = list(merged.values())
        RESULTS.parent.mkdir(exist_ok=True)
        RESULTS.write_text(json.dumps(combined, indent=2), encoding="utf8")
        print(profiles(combined))
