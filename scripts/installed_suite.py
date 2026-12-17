"""Run bounded, sequential, local-only probes with synthetic inputs."""

import argparse, sys, json, time, base64, io
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config.settings import ROOT, load
from providers.models import ProviderManager
from providers.ollama import Ollama
from PIL import Image, ImageDraw
import psutil
from scripts.compare_qwen import CHECKS, SCHEMA, PROMPT


def main():
    manager = ProviderManager(load().host)
    rows = []
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("models", nargs="*", default=["qwen3:4b", "qwen3:8b"])
    args = parser.parse_args()
    installed = set(manager.installed())
    if missing := set(args.models) - installed:
        parser.error("Missing installed models: " + ", ".join(sorted(missing)))
    for name in args.models:
        client = Ollama(manager.host, name)
        caps = manager.capabilities(name)
        row = dict(model=name, cases=[], vision=None)
        rows.append(row)
        try:
            for i, (question, expected) in enumerate(CHECKS):
                if psutil.virtual_memory().available < 400 * 2**20:
                    raise RuntimeError("Low available RAM")
                start = time.monotonic()
                body = dict(
                    model=name,
                    stream=True,
                    messages=[
                        dict(role="system", content=PROMPT),
                        dict(role="user", content=question),
                    ],
                    format=SCHEMA,
                    options=dict(num_ctx=2048, num_predict=320, temperature=0, seed=27),
                )
                if name.startswith("qwen"):
                    body["think"] = False
                if name.startswith("gpt-oss"):
                    body["think"] = "low"
                answer = ""
                first = None
                with client.request("/api/chat", body) as res:
                    for line in res:
                        event = json.loads(line)
                        token = event.get("message", {}).get("content", "")
                        if token and first is None:
                            first = time.monotonic() - start
                        answer += token
                try:
                    ok = json.loads(answer) == {"actions": expected}
                except ValueError:
                    ok = False
                row["cases"].append(
                    dict(
                        ok=ok,
                        first=first,
                        total=time.monotonic() - start,
                        tps=event.get("eval_count", 0)
                        / max(0.001, event.get("eval_duration", 0) / 1e9),
                    )
                )
                if i == 0:
                    info = next(
                        m
                        for m in manager.info("/api/ps")["models"]
                        if m["name"] == name
                    )
                    row.update(
                        load_s=event.get("load_duration", 0) / 1e9,
                        vram_mib=info["size_vram"] // 2**20,
                        model_mib=info["size"] // 2**20,
                    )
            if caps.supports_vision:
                img = Image.new("RGB", (320, 180), "white")
                ImageDraw.Draw(img).rectangle((50, 30, 270, 150), fill="red")
                buf = io.BytesIO()
                img.save(buf, "PNG")
                start = time.monotonic()
                ans = manager.info(
                    "/api/chat",
                    dict(
                        model=name,
                        messages=[
                            dict(
                                role="user",
                                content="Which color is the rectangle? One word.",
                                images=[base64.b64encode(buf.getvalue()).decode()],
                            )
                        ],
                        stream=False,
                        options=dict(num_ctx=2048, num_predict=128),
                    ),
                )
                row["vision"] = dict(
                    correct="red" in ans["message"]["content"].lower(),
                    seconds=time.monotonic() - start,
                )
        except Exception as exc:
            row["error"] = str(exc)
        finally:
            manager.info("/api/generate", dict(model=name, keep_alive=0, stream=False))
            (ROOT / "data/installed-suite.json").write_text(json.dumps(rows, indent=2))
            print(
                name,
                sum(c["ok"] for c in row["cases"]),
                row.get("error", ""),
                flush=True,
            )


if __name__ == "__main__":
    main()
