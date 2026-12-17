"""Speech-length chat responses through the actual JARVIS assistant, with no tools."""
import sys
from pathlib import Path
import time
import json
from dataclasses import replace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import psutil
from config.settings import ROOT,load
from core.assistant import Assistant
from providers.ollama import Ollama
from providers.base import ProviderError

prompts = ["Explain recursion in two sentences.", "What is the difference between RAM and storage in one sentence?"]

def run(model):
    settings = replace(load(), model=model)
    rows=[]
    for prompt in prompts:
        if psutil.virtual_memory().available < 550*2**20:
            raise SystemExit("Low memory")
        assistant=Assistant(settings,Ollama(settings.host,model))
        start=time.monotonic()
        first=None
        answer=""
        try:
            for part in assistant.reply(prompt):
                if first is None and part:
                    first=round(time.monotonic()-start,3)
                answer+=part
        except ProviderError as exc:
            print(exc)
        row={"prompt":prompt,"first":first,"total":round(time.monotonic()-start,3),"answer":answer[:640]}
        rows.append(row)
        print(row,flush=True)
        (ROOT/"data"/f"chat-{model.split(':')[1]}.json").write_text(json.dumps(rows,indent=2))

if __name__=="__main__":
    run(sys.argv[1])
