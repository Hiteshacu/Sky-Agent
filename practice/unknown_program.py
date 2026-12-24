"""A task in a real Windows program that no AI knows (studio.ps1), with the real mouse. Its help stands on the pages in web.py, next to a trap.
    python practice/unknown_program.py <folder for pictures>      (SKY_MODEL set: that AI works; else fixed answers)
First Sky has to find out how it is done. Then the same with another size, from its memory. Only for a computer that nobody works on, such as GitHub's."""
import faulthandler, json, os, pathlib, re, subprocess, sys, tempfile, time
root = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(root), str(root / "practice")]
if sys.platform != "win32" or not (os.environ.get("GITHUB_ACTIONS") or os.environ.get("SKY_REAL")):
    sys.exit("this takes the mouse; set SKY_REAL=1 on a computer that nobody works on")
import web  # noqa: E402
from skyagent import agent as am, graph, screen, taskbrain, winapi  # noqa: E402
from skyagent.config import Settings  # noqa: E402
from skyagent.inputs import Control  # noqa: E402

OUT = pathlib.Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
MODEL = os.environ.get("SKY_MODEL", "")
searched, _ = web.stand_in()
state = pathlib.Path(tempfile.mkdtemp()) / "studio.txt"
SAY = [("change the paper size to A5 and turn it to landscape in Maple Studio", "leaf C3|true"), ("change the paper size to A3 and turn it to landscape in Maple Studio", "leaf C1|true")]
HOW = {"sure": "yes", "search": "", "steps": [{"do": d, "see": s, "page": 1} for d, s in (("Open the menu “Stock”.", "Leaf"), ("Choose “Leaf…”.", "Cut"), ("Under “Cut” choose “C3”, which is A5.", ""), ("Tick “Across the loom”.", ""), ("Click “Keep”.", ""))],
       "facts": ["C1 is A3, C2 is A4, C3 is A5."]}


class Fixed:
    """Answers of a good AI: the control with this name, whatever number it has."""
    online, title = False, "fixed answers"
    def __init__(self, plan): self.plan = list(plan)
    def decide(self, messages, form, stop, most=0, deep=False, **_):
        if "steps" in form["properties"]: return HOW
        if "action" not in form["properties"]: return {n: ("yes" if "yes" in p.get("enum", []) else p.get("enum", [""])[0] if p.get("type") == "string" else [] if p.get("type") == "array" else 0) for n, p in form["properties"].items()}
        action, name = self.plan.pop(0)
        shown = messages[-1]["content"]; number = 0
        if action == "click":
            hits = [int(m[1]) for m in re.finditer(r"\[(\d+)\] [^\[\"]*\"" + re.escape(name) + r"(?:…|\.\.\.|:)?\"", shown[shown.index("SCREEN:"):])]
            if not hits: print("      not on the screen:", name, "\n", shown[:1500], flush=True); return {"seen": "", "action": "impossible", "number": 0, "text": name + " is not there"}
            number = hits[0]
        return {"seen": "", "action": action, "number": number, "text": "The paper is set." if action == "finished" else "", "at": 0}


CLICKS = [[("look_up", ""), ("click", "Stock"), ("click", "Leaf"), ("click", "Cut"), ("click", "C3"), ("click", "Across the loom"), ("click", "Keep"), ("finished", "")], [("click", "C1"), *[("finished", "")] * 3]]


class Host:
    def status(self, x="", *a, **k):
        if "thinking…" not in str(x): print("     .", str(x)[:230], flush=True)
    def say(self, *a, **k): pass
    point = draw = clear_drawings = start_research = say
    def confirm(self, what, *a): print("     CONFIRM", what[:200], flush=True); return False
    def ask(self, q): print("     asked:", q[:200], flush=True); return None
    def own_window(self, h): return False
    def target_window(self): return winapi.root_window(winapi.foreground_window())


real = taskbrain.TaskBrain.decide
def decide(self, messages, *a, **k):
    b = time.time(); answer = real(self, messages, *a, **k); print(f"      the AI took {time.time() - b:.0f} s:", json.dumps(answer, ensure_ascii=False)[:700], flush=True)
    if os.environ.get("SKY_TRACE"):
        with open(os.environ["SKY_TRACE"], "a", encoding="utf-8") as f: f.write(json.dumps({"shown": messages[-1]["content"], "answer": answer}, ensure_ascii=False) + "\n")
    return answer
taskbrain.TaskBrain.decide = decide
program = subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(root / "practice" / "studio.ps1"), str(state)], stdin=subprocess.DEVNULL, stdout=open(state.with_name("said.txt"), "w"), stderr=subprocess.STDOUT)
for _ in range(240):
    time.sleep(0.5)
    if w := next((w for w in winapi.app_windows() if "Maple Studio" in w.title), None): break
else:
    screen.grab(winapi.window_rect(winapi.foreground_window())).save(OUT / "no-studio.png")
    print("it said:", state.with_name("said.txt").read_text(errors="replace")[:1500], "| state:", state.exists() and state.read_text(encoding="utf-8-sig"), "| ended:", program.poll(), "| windows:", [(x.process, x.title) for x in winapi.app_windows()]); sys.exit("FAIL the program did not start")
winapi.focus_window(w.hwnd); time.sleep(1)
agent, good = am.Agent(Settings(local_model=MODEL), Host()), 0
agent.graph.close(); agent.graph = graph.Graph(None); agent.mind.save = lambda: None  # nothing of the practice is kept
for i, (words, wanted) in enumerate(SAY):
    if not MODEL: taskbrain.choose = lambda settings, mind=Fixed(CLICKS[i]): mind
    faulthandler.dump_traceback_later(5, repeat=True) if not MODEL else None  # where does it wait?
    winapi.focus_window(w.hwnd); time.sleep(0.5); print(f"\n== {words}", flush=True); began = time.monotonic(); looked = len(searched); answers = 0
    try: result = agent.run(words, Control())
    except Exception as error:
        import traceback; traceback.print_exc(); result = am.RunResult(f"{type(error).__name__}: {error}", False, [])
    faulthandler.cancel_dump_traceback_later(); took = time.monotonic() - began; screen.grab(winapi.window_rect(w.hwnd)).save(OUT / f"studio-{i}.png")
    told = state.read_text(encoding="utf-8-sig").splitlines(); last = ([x for x in told if x.startswith("leaf ")] or [""])[-1]
    ok = last == wanted and result.success and (len(searched) > looked) == (i == 0); good += ok
    print("OK  " if ok else "FAIL", f"unknown {i + 1}", "|", words, "|", result.summary[:300].replace("\n", " / "), "|", told, "| looked it up:", len(searched) > looked, f"| {took:.0f} s", flush=True)
print("     learned:", agent.graph.ways(), flush=True)
program.kill(); print(f"{good}/{len(SAY)}", flush=True); os._exit(good != len(SAY))
