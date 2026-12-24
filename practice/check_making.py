"""The hands of the workshop with real programs, without an AI:  python practice/check_making.py   (about 10 seconds)

Starts only Python, with small scripts made here, in a temporary folder. Shows that a program is started, read, stopped
after its time together with what it started, and gets no keys; and that a whole piece of work with fixed answers ends right."""
import os, sys, tempfile, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from skyagent import agent as A, bench, taskbrain, workshop
from skyagent.config import Settings
from skyagent.inputs import Control
TMP = tempfile.TemporaryDirectory(prefix="sky-making-", ignore_cleanup_errors=True); HOME = Path(TMP.name); faults = []
def right(what, ok, more=""):
    print("OK  " if ok else "FAIL", what, more, flush=True); faults.append(what) if not ok else None
os.environ["MAPLE_API_KEY"] = "not-for-programs"
b = bench.Bench(HOME / "a", {"python": bench.find("python")}); b.folder.mkdir()
def run(name, code, longest=60.0, stopped=lambda: False):
    b.write(name, code); return b.run(b.command(f"python {name}"), f"python {name}", stopped, longest)
r = run("hello.py", "print('grüße ₹5')\nopen('new.txt','w').write('x')"); right("it runs and is read", r.ok and "grüße ₹5" in r.text and "new.txt" in r.text, repr(r.text))
r = run("bad.py", "import sys\nprint('no')\nsys.exit(3)"); right("a failure is a failure", not r.ok and "exit code 3" in r.text)
r = run("key.py", "import os\nprint([k for k in os.environ if 'KEY' in k or 'TOKEN' in k])"); right("no keys", r.ok and "[]" in r.text, repr(r.text))
r = run("ask.py", "input('name? ')"); right("a question of the program does not hang", not r.ok and "EOF" in r.text)
beat = "import time\nfrom pathlib import Path\nfor i in range(100): Path('beat.txt').write_text(str(i)); time.sleep(0.1)"
b.write("child.py", beat)
t = time.time(); r = run("forever.py", "import subprocess, sys, time\nsubprocess.Popen([sys.executable, 'child.py'])\ntime.sleep(60)", 2.0); right("it is stopped after its time", not r.ok and "did not end" in r.text and time.time() - t < 15, f"{time.time() - t:.1f} s")
if os.name == "nt":
    time.sleep(0.5); one = (b.folder / "beat.txt").read_text(); time.sleep(1); right("and so is what it started", (b.folder / "beat.txt").read_text() == one)
t = time.time(); r = run("stop.py", "import time\ntime.sleep(60)", 60.0, lambda: time.time() - t > 1); right("Stop ends it", not r.ok and time.time() - t < 10, f"{time.time() - t:.1f} s")
workshop.home = lambda: HOME / "work"; bench.on_this_pc = lambda: {"python": bench.find("python")}
class Fixed:
    title, online = "fixed answers", False
    def __init__(self, *answers): self.answers = list(answers)
    def decide(self, *_, **__): return self.answers.pop(0)
class Host:
    confirms = []
    def confirm(self, text, *_): self.confirms.append(text); return True
    def __getattr__(self, _): return lambda *a, **k: None
taskbrain.choose = lambda _: Fixed({"points": ["add gives the sum"]}, {"why": "", "action": "write_file", "file": "add.py", "text": "def add(a, b):\n    return a - b"},
    {"why": "", "action": "write_file", "file": "test_add.py", "text": "from add import add\nassert add(2, 3) == 5\nprint('PASS')", "command": "python test_add.py"},
    {"why": "", "action": "finished", "text": "It adds.", "proofs": [3]},  # it does not: the test failed
    {"why": "", "action": "change_file", "file": "add.py", "old": "a - b", "text": "a + b", "command": "python test_add.py"},
    {"why": "", "action": "finished", "text": "It adds.", "proofs": [5]}, {"point_1": "yes", "missing": ""})
a = A.Agent(Settings(), Host()); a.mind.save = lambda: None; r = a._make("write a python program that adds two numbers", Control(), [])
right("a whole piece of work", r.success and "Checked by running it" in r.summary and len(Host.confirms) == 2, r.summary.replace("\n", " / "))
print("faults:", faults or "none", flush=True); TMP.cleanup(); os._exit(bool(faults))
