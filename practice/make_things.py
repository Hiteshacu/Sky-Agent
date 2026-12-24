"""Making things for real:  python practice/make_things.py counter program   (needs the task AI and the programs, e.g. Icarus Verilog)

The files go into a folder of their own under SKY_WORK or the temporary folder. Every Allow is given here by the test, but
code that would do more than work in its folder is refused. A result is judged by a check that the AI never sees.
SKY_MODEL, SKY_ONLINE, SKY_TRACE as in hidden.py.
"""
import json, os, re, subprocess, sys, tempfile, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from skyagent import agent as A, bench, providers, taskbrain, workshop
from skyagent.config import Settings
from skyagent.inputs import Control
WORK = Path(os.environ.get("SKY_WORK") or tempfile.mkdtemp(prefix="sky-work-"))
workshop.home = lambda: WORK
if os.environ.get("SKY_SLOW"): workshop.MINUTES *= float(os.environ["SKY_SLOW"])

def sh(folder, *words): return subprocess.run(words, cwd=folder, capture_output=True, text=True, timeout=60)
def module(folder, wanted):
    """The names of the module and of its ports, whatever the AI called them."""
    text = "\n".join(p.read_text() for p in folder.glob("*.v") if "test" not in p.name and "tb" not in p.name)
    m = re.search(r"module\s+(\w+)\s*(?:#\s*\(.*?\)\s*)?\((.*?)\)\s*;", text, re.S); assert m, "no module"
    ports = re.findall(r"\w+", re.sub(r"\[.*?\]|\b(?:input|output|wire|reg|logic|signed)\b|//.*", " ", m[2])); return m[1], ports, text
def counter(folder):
    name, ports, _ = module(folder, 4); low = {p.lower(): p for p in ports}
    clk = next(p for k, p in low.items() if "cl" in k); rst = next(p for k, p in low.items() if "r" in k and "s" in k and k != "clk"); en = next(p for k, p in low.items() if k.startswith("en")); q = next(p for p in ports if p not in (clk, rst, en))
    neg = rst.lower().endswith(("n", "_b")); on, off = ("0", "1") if neg else ("1", "0")
    (folder / "hidden_check.sv").write_text(f"""module hidden; reg c=0,r={on},e=0; wire [3:0] q; integer i,bad=0; {name} u(.{clk}(c),.{rst}(r),.{en}(e),.{q}(q)); always #5 c=~c;
initial begin repeat(3) @(negedge c); if(q!==0) bad=bad+1; r={off}; e=1; for(i=1;i<=20;i=i+1) begin @(negedge c); if(q!==(i%16)) bad=bad+1; end e=0; repeat(3) begin @(negedge c); if(q!==4) bad=bad+1; end $display("bad=%0d",bad); $finish; end endmodule""")
    files = [p.name for p in folder.glob("*.v") if "module "+name in p.read_text()][:1]
    out = sh(folder, "iverilog", "-g2012", "-s", "hidden", "-o", "hidden.vvp", "hidden_check.sv", *files); return out.stderr[:300] or sh(folder, "vvp", "-n", "hidden.vvp").stdout.strip()
def words(folder):
    prog = [p for p in folder.glob("*.py") if "test" not in p.name]; assert prog, "no program"
    code = f"import importlib.util as u\ns=u.spec_from_file_location('m',{str(prog[0])!r}); m=u.module_from_spec(s); s.loader.exec_module(m)\nr=m.top_words('b a b. A, c! B')\nprint([list(x) for x in r]==[['b',3],['a',2],['c',1]] or r)"
    return sh(folder, sys.executable, "-I", "-c", code).stdout.strip() or "it does not run"
def stand(folder):
    stl = list(folder.glob("*.stl")); assert stl, "no part"
    nums = [tuple(map(float, m)) for m in re.findall(r"vertex\s+(\S+)\s+(\S+)\s+(\S+)", stl[0].read_text(errors="replace"))]
    size = sorted(max(n[i] for n in nums) - min(n[i] for n in nums) for i in range(3)); return f"size={size}"
def filt(folder):
    net = [p for p in folder.rglob("*") if p.suffix in (".cir", ".sp", ".net")]; assert net, "no circuit"
    val = lambda x: float(re.match(r"[\d.]+", x)[0]) * {"k": 1e3, "u": 1e-6, "n": 1e-9, "p": 1e-12, "m": 1e-3}.get((re.sub(r"[\d.]+", "", x) or " ")[0].lower(), 1)
    t = net[0].read_text().partition("\n")[2]; r = val(re.search(r"^R\w*\s+\S+\s+\S+\s+(\S+)", t, re.M | re.I)[1]); c = val(re.search(r"^C\w*\s+\S+\s+\S+\s+(\S+)", t, re.M | re.I)[1]); return f"f={1/(6.283185*r*c):.0f}"
T = {
    "counter": ("design a 4 bit counter chip in Verilog that counts up only when enable is on and goes back to zero on reset", counter, lambda r: r == "bad=0"),
    "program": ("write a Python program words.py with a function top_words(text) that counts how often each word occurs, ignoring capital letters and punctuation, and returns a list of (word, count) with the most frequent first", words, lambda r: r == "True"),
    "part": ("design a 3D part in OpenSCAD, a mounting plate 60 mm long, 40 mm wide and 5 mm thick with four screw holes of 4 mm", stand, lambda r: [round(x) for x in json.loads(r[5:])] == [5, 40, 60]),
    "filter": ("design an RC low pass filter with a cutoff of 1 kHz and simulate it in ngspice", filt, lambda r: 900 <= float(r[2:]) <= 1100),
}
class Host:
    def __init__(self): self.confirms = []
    def confirm(self, text, level, countdown): self.confirms.append(text); return "Careful:" not in text
    def ask(self, q): print("     ? " + q[:200], flush=True); return "Choose what is usual"
    def status(self, text, *_): print("     . " + text[:200].replace("\n", " / "), flush=True)
    def __getattr__(self, _): return lambda *a, **k: None
if os.environ.get("SKY_TRACE"):
    real = taskbrain.TaskBrain.decide
    def decide(self, messages, form, stop, most=260, deep=False):
        b = time.time(); a = real(self, messages, form, stop, most, deep)
        with open(os.environ["SKY_TRACE"], "a", encoding="utf-8") as f: f.write(json.dumps({"seconds": round(time.time() - b, 1), "shown": messages[-1]["content"], "answer": a}, ensure_ascii=False) + "\n")
        return a
    taskbrain.TaskBrain.decide = decide
good = 0
for name in sys.argv[1:] or T:
    task, look, right = T[name]; host = Host(); s = Settings(local_model=os.environ.get("SKY_MODEL", ""))
    if os.environ.get("SKY_ONLINE"): 
        s.task_ai, s.task_service = "online", os.environ["SKY_ONLINE"].replace("1", "nvidia"); s.task_model = os.environ.get("SKY_MODEL", "")
        setattr(s, f"{s.task_service}_api_key", os.environ.get(providers.PROVIDERS[s.task_service].key_names[0]) or "kept-by-the-network")
    a = A.Agent(s, host); a.mind.save = lambda: None; began = time.time(); r = a._make(task, Control(), []); took = time.time() - began
    folder = max((p for p in WORK.iterdir() if p.is_dir()), key=lambda p: p.stat().st_mtime)
    try: judged = look(folder)
    except Exception as e: judged = f"{type(e).__name__}: {e}"[:200]
    try: ok = bool(right(judged))
    except Exception: ok = False
    good += ok and r.success
    print("OK  " if ok and r.success else "FAIL", name, "|", r.summary.replace("\n", " / ")[:700], "| judge:", judged, f"| {took:.0f}s | {len(host.confirms)} times asked | {len(r.steps)} steps", flush=True)
print(f"{good}/{len(sys.argv[1:] or T)}"); os._exit(0)
