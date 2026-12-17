from pathlib import Path
import sys, json, psutil

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config.settings import load
from providers.models import ProviderManager, RESULTS
from providers.base import ProviderError

manager = ProviderManager(load().host)
print("Available RAM  %.1f GiB" % (psutil.virtual_memory().available / 2**30))
try:
    loaded = {m["name"]: m for m in manager.info("/api/ps")["models"]}
    for name in manager.installed():
        print(
            name,
            "unloaded"
            if name not in loaded
            else "loaded · %.1f GiB in VRAM"
            % (loaded[name].get("size_vram", 0) / 2**30),
        )
except ProviderError as exc:
    print(exc)
if RESULTS.exists():
    for r in json.loads(RESULTS.read_text("utf8")):
        print(
            r["model"],
            r["score"],
            "/ 5  · ",
            r["tps"],
            "tokens/s · first token",
            r["latency"],
            "s",
        )
