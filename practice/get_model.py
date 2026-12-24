"""The whole way behind the button "Run on open source model", for real: installs Ollama and downloads a model.
python practice/get_model.py qwen3.5:4b    Only for a computer of GitHub, or if you want both on this PC."""
import sys,pathlib,time
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent.parent))
from skyagent import ears,localai,taskbrain
from skyagent.config import Settings
model=sys.argv[1]; print(f"memory {ears.memory_gb():.1f} GB, would choose {localai.fitting()!r}; Ollama here before: {localai.program()!r}")
began=time.time(); last=""
def progress(what,percent):
    global last
    now=f"{what} {percent//25*25}%" if percent>=0 else what
    if now!=last: last=now; print(f"{time.time()-began:6.0f} s  {now}",flush=True)
localai.set_up(model,progress,lambda: False)
print(f"{time.time()-began:6.0f} s  all there: {localai.program()}",taskbrain.on_this_pc(True))
again=time.time(); localai.set_up(model,progress,lambda: False); print(f"a second time: {time.time()-again:.1f} s")
lines=taskbrain.check(Settings(task_ai="laptop",local_model=model)); print(*lines); sys.exit(any(l.startswith("✗") for l in lines))
