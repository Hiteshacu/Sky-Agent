"""Clicking and Enter on REAL Windows, in real Edge: does the click arrive, is it said when nothing happened, and how long does it take?
No AI is asked and nothing leaves this computer: the page is a small one from a server here, and it tells itself what arrived.
It uses the real mouse and keyboard: only for a computer that nobody works on, such as GitHub's.
    python practice/real_click.py <folder for pictures>"""
import http.server, json, os, pathlib, subprocess, sys, tempfile, threading, time
root = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root))
if sys.platform != "win32" or not (os.environ.get("GITHUB_ACTIONS") or os.environ.get("SKY_REAL")):
    sys.exit("this takes the mouse and the keyboard; set SKY_REAL=1 on a computer that nobody works on")
OUT = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "pictures")
OUT.mkdir(parents=True, exist_ok=True)
import tkinter as tk  # noqa: E402
from skyagent import agent as am, inputs, screen, winapi  # noqa: E402
from skyagent.config import Settings  # noqa: E402
from skyagent.inputs import Control  # noqa: E402

PAGE = """<!doctype html><title>Clicks</title><style>body{font:18px sans-serif;margin:30px}button,input{font-size:20px;padding:10px 20px}#words{margin:40px 0;width:500px}li{line-height:26px}</style>
<button id=c onclick="n++;this.textContent='Count '+n;tell('count '+n)">Count</button> <button onclick="tell('nothing seen')" style="transition:none">Silent</button>
<p id=words>Only words stand here, and a click on them does nothing at all.</p>
<button onclick="tell('subscribed')">Subscribe</button> <input type=search id=s aria-label="Search the shop" placeholder="Search the shop" onkeydown="if(event.key=='Enter'){tell('enter '+this.value);document.getElementById('found').textContent+='Results for '+this.value+'. '}">
<p id=found></p><ol id=l></ol>
<script>let n=0;function tell(t){fetch('/',{method:'POST',body:JSON.stringify({t,y:scrollY})})}
document.getElementById('l').innerHTML=Array.from({length:1500},(_,i)=>`<li><a href="#p${i}">Lamp number ${i+1}</a> <span>costs ${i%90+10} dollars</span></li>`).join('');
let was=0;setInterval(()=>{if(scrollY!=was){was=scrollY;tell('scrolled')}},100)</script>"""
log: list[dict] = []


class Server(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        raw = PAGE.encode()
        self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.send_header("Content-Length", str(len(raw))); self.end_headers(); self.wfile.write(raw)

    def do_POST(self):
        log.append(json.loads(self.rfile.read(int(self.headers["Content-Length"])))); self.send_response(204); self.end_headers()

    def log_message(self, *_): pass


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Server)
threading.Thread(target=server.serve_forever, daemon=True).start()


class Host:
    def status(self, *a, **k): pass
    say = point = draw = clear_drawings = start_research = status
    def confirm(self, what, *a): print("      asked:", " ".join(what.split())[:170]); return True
    def ask(self, q): print("      asked:", q[:200].replace("\n", " / ")); return None
    def own_window(self, h): return bool(h) and winapi.window_pid(h) == winapi.own_process_id()
    def target_window(self): return edge


edge = 0
agent, faults, count = am.Agent(Settings(), Host()), [], 0


def picture(name):
    try:
        screen.grab(winapi.Rect(0, 0, winapi.user32.GetSystemMetrics(0), winapi.user32.GetSystemMetrics(1))).save(OUT / f"click-{name}.png")
    except Exception as error:
        print("no picture:", error)


def do(text, check, ready=False):
    """Says the sentence; ``check`` gets what the page told since then, and what Sky said. ``ready``: the window was looked at while the user spoke."""
    global count
    count += 1
    if ready:
        agent.look(fresh=True)
    before, began = len(log), time.monotonic()
    try:
        said = agent.run(text, Control()).summary
    except Exception as error:
        said = f"{type(error).__name__}: {error}"
    took = time.monotonic() - began
    time.sleep(0.4)
    new = [e["t"] for e in log[before:]]
    good = bool(check(new, said))
    print(f"{'OK  ' if good else 'FAIL'} {text:32} {took:5.2f} s | page: {new[:4]} | {said[:150]}", flush=True)
    if not good:
        faults.append(text); picture(f"{count}")


def where(name):
    e = next(e for e in screen.observe(edge).elements if name in e.name)
    return e.center


WINDOW = """import sys,tkinter as tk
r=tk.Tk();r.title(sys.argv[1]);r.geometry(sys.argv[2]);r.attributes('-topmost',True);tk.Label(r,text='Another program').pack();r.mainloop()"""
try:
    program = next(p for p in (pathlib.Path(os.environ[v]) / "Microsoft/Edge/Application/msedge.exe" for v in ("ProgramFiles(x86)", "ProgramFiles") if v in os.environ) if p.is_file())
    subprocess.Popen([str(program), f"--user-data-dir={tempfile.mkdtemp()}", "--no-first-run", "--no-default-browser-check", "--disable-features=msEdgeSidebarV2", "--start-maximized", f"http://127.0.0.1:{server.server_port}/"])
    for _ in range(60):
        time.sleep(0.5)
        found = [w.hwnd for w in winapi.app_windows() if "Clicks" in w.title]
        if found and any("Count" in e.name for e in screen.observe(found[0]).elements):
            edge = found[0]; break
    winapi.focus_window(edge)
    time.sleep(1)
    picture("0")
    with winapi.physical_pixels():
        c = Control()
        do("click count", lambda new, said: any(t.startswith("count") for t in new) and "no change" not in said)
        do("click", lambda new, said: any(t.startswith("count") for t in new) and "no change" not in said)  # the mouse still stands there
        do("click again", lambda new, said: any(t.startswith("count") for t in new))
        inputs.move_to(*where("Only words"), c) if any("Only words" in e.name for e in screen.observe(edge).elements) else inputs.move_to(where("Count")[0] + 60, where("Count")[1] + 75, c)
        do("click", lambda new, said: not new and "no change" in said)
        do("type lemon rice in the search box", lambda new, said: "enter lemon rice" in new)  # in a search box this is a search
        do("click enter", lambda new, said: "enter lemon rice" in new and "no change" not in said)
        inputs.click(where("Count")[0] + 60, where("Count")[1] + 75, c)  # the user clicks beside it: the box has no cursor any more
        do("press the enter button", lambda new, said: "enter lemon rice" in new)
        x, y = where("Count")
        ready = threading.Event(); mine: list = []
        def own():
            r = tk.Tk(); r.title("Mine"); r.overrideredirect(True); r.geometry(f"260x160+{x - 60}+{y - 60}"); r.attributes("-topmost", True); mine.append(r)
            r.after(500, ready.set); r.mainloop()
        threading.Thread(target=own, daemon=True).start(); ready.wait(10)
        do("click count", lambda new, said: any(t.startswith("count") for t in new))  # Sky's own window lies over it
        from skyagent import touch
        print("     my window is there again:", touch._ours(touch.root_at(x, y))); faults += [] if touch._ours(touch.root_at(x, y)) else ["my window is gone"]
        mine[0].after(0, mine[0].destroy); time.sleep(0.5)
        other = subprocess.Popen([sys.executable, "-c", WINDOW, "Other program", f"300x200+{x - 60}+{y - 60}"]); time.sleep(3)
        winapi.focus_window(edge); time.sleep(0.5)
        print("     over it lies:", repr(touch.covered(x, y, edge)))
        do("click count", lambda new, said: any(t.startswith("count") for t in new) or "lies over it" in said)
        other.kill(); time.sleep(0.5)
        do("right click", lambda new, said: "no change" not in said)
        do("press escape", lambda new, said: "escape" in said)
        do("scroll down", lambda new, said: "scrolled" in new)
        do("scroll down", lambda new, said: "scrolled" in new)
        do("down", lambda new, said: "scrolled" in new)
        do("scroll up", lambda new, said: "scrolled" in new)
        do("scroll to the top", lambda new, said: True)
        time.sleep(1)
        do("click count", lambda new, said: any(t.startswith("count") for t in new), ready=True)
        for ready in (True, False):
            do("click subscribe", lambda new, said: "subscribed" in new, ready=ready)
        import cProfile, pstats
        p = cProfile.Profile(); p.enable()
        do("click count", lambda new, said: any(t.startswith("count") for t in new))
        p.disable(); pstats.Stats(p).sort_stats("cumtime").print_stats(25)
        for name, work in (("reading the whole window", agent._observe), ("only which window it is", agent._glance), ("what is further down", lambda: screen.out_of_view(edge)), ("looking for what scrolls", lambda: screen.scroll_areas(edge)), ("the same part again", lambda: agent._scroll_parts(edge, False))):
            took = []
            for _ in range(4):
                began = time.monotonic(); work(); took.append(time.monotonic() - began)
            print(f"     {name}: {sorted(took)[1]:.3f} s")
except Exception as error:
    import traceback; traceback.print_exc(); faults.append(str(error)); picture("error")
print(f"{count} orders, faults: {faults}")
sys.stdout.flush()
os._exit(1 if faults else 0)
