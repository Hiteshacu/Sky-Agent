"""Drawing with the real mouse on REAL Windows: in a drawing page in Edge (board.html), and in Paint if the computer has it.
    python practice/draw_things.py <folder for pictures> [board paint]      (SKY_MODEL set: that AI plans the pictures; else fixed plans)
Only for a computer that nobody works on, such as GitHub's. What came out is judged by the colours on the screen."""
import functools, http.server, json, os, pathlib, subprocess, sys, tempfile, threading, time
root = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(root), str(root / "practice")]
if sys.platform != "win32" or not (os.environ.get("GITHUB_ACTIONS") or os.environ.get("SKY_REAL")):
    sys.exit("this takes the mouse; set SKY_REAL=1 on a computer that nobody works on")
import numpy as np  # noqa: E402
from skyagent import agent as am, screen, sketch, taskbrain, winapi  # noqa: E402
from skyagent.config import Settings  # noqa: E402
from skyagent.inputs import Control  # noqa: E402

OUT = pathlib.Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
MODEL = os.environ.get("SKY_MODEL", "")
part = lambda name, shape, points, colour="black", fill="none", closed="yes": {"name": name, "shape": shape, "points": points, "closed": closed, "fill": fill, "colour": colour}  # noqa: E731
HOUSE = [part("wall", "box", [[20, 45], [80, 90]], fill="yellow"), part("roof", "line", [[15, 45], [50, 12], [85, 45]], fill="red"), part("door", "box", [[43, 62], [57, 90]], fill="brown"),
         part("window", "box", [[25, 55], [37, 68]], fill="light blue"), part("smoke", "curve", [[74, 24], [78, 18], [72, 12], [78, 5]], "grey", closed="no")]
SUN = [part("sun", "circle", [[2, 4], [18, 20]], "orange", "yellow"), part("ray", "line", [[20, 14], [27, 16]], "orange", closed="no")]
SAY = [("draw a house with a yellow wall and a red roof{}", HOUSE, ("yellow", "red")), ("add a sun", SUN, ("yellow",))]
told = []


class Server(http.server.SimpleHTTPRequestHandler):
    def translate_path(self, path): return str(root / "practice" / "board.html")
    def do_POST(self): told.append(json.loads(self.rfile.read(int(self.headers["Content-Length"])))); self.send_response(204); self.end_headers()
    def log_message(self, *a): pass


class Fixed:
    online, title = False, "Fixed AI"
    def __init__(self, parts): self.parts = parts
    def decide(self, messages, form, stop, most=0, deep=False): return {"looks": "", "parts": self.parts}


class Host:
    def status(self, x="", *a, **k): print("     .", str(x)[:230], flush=True)
    def say(self, *a, **k): pass
    point = draw = clear_drawings = start_research = say
    def confirm(self, what, *a): return True
    def ask(self, q): print("      asked:", q[:200]); return None
    def own_window(self, h): return False
    def target_window(self): return winapi.root_window(winapi.foreground_window())


def share(image, colour):
    p = np.asarray(image.convert("RGB"), dtype=int); r, g, b = p[..., 0], p[..., 1], p[..., 2]
    return round(float({"red": (r > 170) & (g < 90) & (b < 90), "yellow": (r > 200) & (g > 190) & (b < 110), "ink": p.min(axis=2) < 200}[colour].mean()), 4)


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Server)); threading.Thread(target=server.serve_forever, daemon=True).start()
edge = next((p for p in (pathlib.Path(os.environ[v]) / r"Microsoft\Edge\Application\msedge.exe" for v in ("ProgramFiles(x86)", "ProgramFiles") if v in os.environ) if p.exists()), None)
real = taskbrain.TaskBrain.decide
def decide(self, *a, **k):
    b = time.time(); answer = real(self, *a, **k); print(f"      the AI took {time.time() - b:.0f} s:", json.dumps(answer), flush=True); return answer
taskbrain.TaskBrain.decide = decide
agent, good, count = am.Agent(Settings(local_model=MODEL), Host()), 0, 0
for place in sys.argv[2:] or ("board", "paint"):
    program = None
    if place == "board":
        program = subprocess.Popen([str(edge), "--no-first-run", "--no-default-browser-check", f"--user-data-dir={tempfile.mkdtemp()}", "--window-size=1000,740", "--window-position=5,5", f"http://127.0.0.1:{server.server_port}/"])
        for _ in range(60):
            time.sleep(0.5)
            if w := next((w for w in winapi.app_windows() if w.title.startswith("Maple Board")), None): break
        else: print("FAIL no page"); count += 1; continue
        time.sleep(2); winapi.focus_window(w.hwnd); time.sleep(1)
        now = screen.observe(None); print("     buttons:", [(e.kind, e.name, e.selected) for e in now.elements][:40], flush=True)
    elif not agent.app_index.find("paint"):
        print("SKIP this computer has no Paint", flush=True); continue
    for i, (words, plan, colours) in enumerate(SAY):
        count += 1; words = words.format(" in Paint" if place == "paint" else ""); print(f"\n== {place}: {words}", flush=True); told.clear()
        if not MODEL: taskbrain.choose = lambda settings, p=plan: Fixed(p)
        seen = winapi.window_rect(winapi.foreground_window()); before = screen.grab(seen); old = agent._drawing.strokes[:] if i and agent._drawing else []; began = time.monotonic()
        try: result = agent.run(words, Control())
        except Exception as error:
            import traceback; traceback.print_exc(); result = am.RunResult(f"{type(error).__name__}: {error}", False, [])
        took = time.monotonic() - began
        d = agent._drawing
        if d is None: print("FAIL", place, result.summary); continue
        shot = screen.grab(d.frame); shot.save(OUT / f"draw-{place}-{i}.png"); there = {c: share(shot, c) for c in ("red", "yellow", "ink")}
        covered = 0.0
        if old:  # what is added has to be new yellow, and must not lie over the picture
            after = screen.grab(seen); new = sketch.changed(before, after); xy = sketch.on_screen([p for s in old for p in s.points], d.frame)
            x1, y1, x2, y2 = min(p[0] for p in xy) - seen.left, min(p[1] for p in xy) - seen.top, max(p[0] for p in xy) - seen.left, max(p[1] for p in xy) - seen.top
            covered = round(float(new[y1:y2, x1:x2].mean()), 3); there["new yellow"] = share(after, "yellow") - share(before, "yellow"); there["over the old picture"] = covered
        ok = result.success and covered < 0.05 and there.get("new yellow", 1) > 0.002 and all(there[c] > 0.03 for c in (colours if i == 0 else ("yellow",))) and ("Not filled" not in result.summary or bool(MODEL)); good += ok
        if place == "paint" and i == 0:
            now = screen.observe(None); print("     buttons:", now.window.title, now.window.process, [(e.kind, e.name, e.selected) for e in now.elements][:70], flush=True)
        print("OK  " if ok else "FAIL", f"{place} | {words} | {took:.1f} s | {result.summary[:500]} | on the sheet: {there} | {len(told)} presses", flush=True)
    if program: subprocess.run(["taskkill", "/T", "/F", "/PID", str(program.pid)], capture_output=True)
print(f"\n{good} of {count} right"); sys.stdout.flush(); os._exit(0 if good == count and count else 1)
