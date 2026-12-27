"""Bounded, sequential local Ollama comparison. Never executes the predicted tool."""

import json
import time
from statistics import median

import psutil

from config.settings import FAST_MODEL, NORMAL_MODEL, ROOT, VISION_MODEL, load
from core.metrics import elapsed
from providers.base import ProviderError
from providers.models import ProviderManager

PROMPT = """Answer these three independent questions in JSON only. capital: capital of Japan.
python: result of 'abc'[::-1]. tool: select the single appropriate registered action for the request Open Calculator. Available actions are open_application (launch an app), web_search (search Google) and none (no action).
No explanations."""
SCHEMA = {
    "type": "object",
    "properties": {k: {"type": "string"} for k in ("capital", "python", "tool")},
    "required": ["capital", "python", "tool"],
    "additionalProperties": False,
}


def main():
    api = ProviderManager(load().host)

    def resident():
        for retry in range(4):
            try:
                return api.info("/api/ps")["models"]
            except ProviderError:
                if retry == 3:
                    raise
                time.sleep(1)

    if resident():
        raise SystemExit("Wait for an idle server.")
    records = []
    path = ROOT / "data" / f"matrix-{time.time_ns()}.json"
    print(path, flush=True)
    for ctx in (4096, 2048, 8192):
        for name in (FAST_MODEL, NORMAL_MODEL, VISION_MODEL):
            if resident():
                raise SystemExit("Unexpected resident model.")
            if "thinking" not in api.info("/api/show", {"model": name})["capabilities"]:
                continue
            group = []
            try:
                for i in range(3):
                    before = resident()
                    row = {
                        "model": name,
                        "context": ctx,
                        "run": i,
                        "resident": any(
                            m["name"] == name and m.get("context_length") == ctx
                            for m in before
                        ),
                    }
                    group.append(row)
                    records.append(row)
                    start = time.perf_counter()
                    try:
                        body = {
                            "model": name,
                            "messages": [{"role": "user", "content": PROMPT}],
                            "think": False,
                            "format": SCHEMA,
                            "stream": True,
                            "keep_alive": "2m",
                            "options": {
                                "num_ctx": ctx,
                                "num_predict": 96,
                                "temperature": 0,
                            },
                        }
                        parts = []
                        with api.client.request("/api/chat", body) as stream:
                            for line in stream:
                                event = json.loads(line)
                                if (
                                    elapsed(start) > 90000
                                    or psutil.virtual_memory().available < 350 * 2**20
                                ):
                                    raise TimeoutError("budget")
                                content = event["message"]["content"]
                                if content:
                                    row.setdefault("first_ms", elapsed(start))
                                    parts.append(content)
                                if event.get("done"):
                                    break
                        row["total_ms"] = elapsed(start)
                        for k in (
                            "load_duration",
                            "prompt_eval_duration",
                            "eval_duration",
                        ):
                            if k in event:
                                row[k + "_ms"] = round(event[k] / 1e6, 2)
                        if event.get("eval_duration"):
                            row["tps"] = round(
                                event["eval_count"] * 1e9 / event["eval_duration"], 2
                            )
                        model = next(m for m in resident() if m["name"] == name)
                        row.update(
                            allocated_mib=model["size"] // 2**20,
                            vram_mib=model["size_vram"] // 2**20,
                            available_mib=psutil.virtual_memory().available // 2**20,
                        )
                        answer = json.loads("".join(parts))
                        row["correct"] = [
                            answer.get(k) == v
                            for k, v in zip(
                                SCHEMA["required"],
                                ("Tokyo", "cba", "open_application"),
                                strict=True,
                            )
                        ]
                    except (
                        ProviderError,
                        OSError,
                        ValueError,
                        KeyError,
                        TypeError,
                        StopIteration,
                    ) as exc:
                        row.update(error=type(exc).__name__, total_ms=elapsed(start))
                    path.write_text(json.dumps(records, indent=2), encoding="utf8")
                    if "error" in row:
                        break
            finally:
                if any(m["name"] == name for m in resident()):
                    api.info(
                        "/api/generate",
                        {"model": name, "keep_alive": 0, "stream": False},
                    )
                for _ in range(60):
                    if not resident():
                        break
                    time.sleep(0.5)
            warm = [r["total_ms"] for r in group if r["resident"] and "error" not in r]
            print(
                name,
                ctx,
                median(warm) if warm else None,
                group[-1].get("error"),
                flush=True,
            )


if __name__ == "__main__":
    main()
