"""One local model at a time. Reports timings and scores, never hidden text."""
from pathlib import Path
import json
import sys
import statistics
import threading
import time

import psutil

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config.settings import ROOT, load
from providers.models import ProviderManager
from providers.ollama import Ollama
from scripts.benchmark_models import CASES

OUT = ROOT / "data"
CHECKS = CASES + [
    ("Sort these numbers ascending: 7, 22, 4. Return each as a separate string.", ["4","7","22"]),
    ("A is before C. B is after A but before C. D is after C. Give the full order as separate letters.", ["A","B","C","D"]),
    ("A shop discounts a 120 dollar item by 25 percent, then adds 10 percent tax. Return only the final number.", ["99"]),
]
PROMPT = ("Return JSON with an actions array of strings. For computer tasks use only ordered action names from "
          "focus, open, cpu, ram, find_file, summarize, youtube_search. For other problems put only requested answers in actions. "
          "Keep reasoning brief, under 80 words.")
SCHEMA={"type":"object","properties":{"actions":{"type":"array","items":{"type":"string"}}},"required":["actions"]}


def run(name,mode):
    host=load().host
    manager=ProviderManager(host)
    assert name in manager.installed()
    client=Ollama(host,name)
    free=lambda: psutil.virtual_memory().available/2**20
    warm=any(m["name"]==name for m in manager.info("/api/ps")["models"])
    initial=free()
    if not warm and initial<2048:
        raise SystemExit("Insufficient headroom for cold start.")
    print(name,mode,"available MiB",round(initial),"already loaded",warm,flush=True)
    dest=OUT/f"comparison-{name.split(':')[1]}-{mode}.json"
    stats={"model":name,"mode":mode,"initial_mib":round(initial),"already_loaded":warm,"cases":[]}
    low=[initial]
    done=threading.Event()
    def watch():
        while not done.wait(.3):
            low[0]=min(low[0],free())
    threading.Thread(target=watch,daemon=True).start()
    try:
        for i,(prompt,answer) in enumerate(CHECKS):
            if free()<500:
                raise SystemExit("Memory guard before request")
            thinking=mode=="deep" or (mode=="adaptive" and i>=6)
            payload={"model":name,"think":thinking,"stream":True,"format":SCHEMA,
                     "options":{"temperature":0,"num_ctx":4096,"num_predict":3072,"seed":27},
                     "messages":[{"role":"system","content":PROMPT},{"role":"user","content":prompt}]}
            start=time.perf_counter()
            ttft=None
            text=""
            with client.request("/api/chat",payload) as response:
                for line in response:
                    row=json.loads(line)
                    if "error" in row:
                        raise RuntimeError("Ollama error")
                    if low[0]<350:
                        raise SystemExit("Memory guard during request")
                    token=row.get("message",{}).get("content","")
                    if token and ttft is None:
                        ttft=round(time.perf_counter()-start,3)
                    text+=token
                    if row.get("done"):
                        break
            try:
                ok=json.loads(text)=={"actions":answer}
            except ValueError:
                ok=False
            case=dict(case=i+1,thinking=thinking,correct=ok,first_s=ttft,elapsed_s=round(time.perf_counter()-start,3),
                      load_s=round(row.get("load_duration",0)/1e9,3),
                      tps=round(row.get("eval_count",0)*1e9/max(1,row.get("eval_duration",1)),2),
                      finish=row.get("done_reason"))
            stats["cases"].append(case)
            if i==0:
                info=next(m for m in manager.info("/api/ps")["models"] if m["name"]==name)
                stats.update(model_mib=round(info["size"]/2**20),vram_mib=round(info["size_vram"]/2**20))
            stats.update(low_mib=round(low[0]),score=sum(c["correct"] for c in stats["cases"]))
            dest.write_text(json.dumps(stats,indent=2))
            print(case,flush=True)
        print("median total",statistics.median(c["elapsed_s"] for c in stats["cases"]))
    finally:
        done.set()


if __name__=="__main__":
    run(sys.argv[1],sys.argv[2])
