"""Choosing a file on REAL Windows: the window "Open" that real Edge brings up for an upload, and the real file explorer.
No AI is asked and nothing leaves this computer: the photo site is practice/sites.html, on a small server here.
It uses the real mouse and keyboard: only for a computer that nobody works on, such as GitHub's.
    python practice/real_upload.py <folder for pictures>
What arrived is told by the page itself, not by Sky."""
import functools, http.server, json, os, pathlib, re, subprocess, sys, tempfile, threading, time
root = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root))
if sys.platform != "win32" or not (os.environ.get("GITHUB_ACTIONS") or os.environ.get("SKY_REAL")):
    sys.exit("this takes the mouse and the keyboard; set SKY_REAL=1 on a computer that nobody works on")
OUT = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "pictures")
OUT.mkdir(parents=True, exist_ok=True)
from PIL import Image  # noqa: E402
from skyagent import agent as am, filepick, files, screen, taskbrain, winapi  # noqa: E402
from skyagent.config import Settings  # noqa: E402
from skyagent.inputs import Control  # noqa: E402

state: dict = {}


class Server(http.server.SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/where"):
            raw = b"<!doctype html><title>Places</title><h1>Cinemas</h1><button onclick=\"navigator.geolocation.getCurrentPosition(()=>document.title='KNOWS',e=>document.title='NO '+e.code)\">Use my current location</button>"
            self.send_response(200); self.send_header("Content-Type", "text/html"); self.send_header("Content-Length", str(len(raw))); self.end_headers(); self.wfile.write(raw)
            return
        super().do_GET()

    def do_POST(self):
        new = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if len(new["log"]) >= len(state.get("log", [])):
            state.update(new)
        self.send_response(204)
        self.end_headers()

    def log_message(self, *_): pass


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Server, directory=str(root / "practice")))
threading.Thread(target=server.serve_forever, daemon=True).start()

shots = files.place("pictures") / "Screenshots"
shots.mkdir(parents=True, exist_ok=True)
for i, n in enumerate((4, 9, 2, 7, 5)):  # newest first: 5, 7, 2, 9, 4. Neither by name nor by number
    p = shots / f"Screenshot ({n}).png"
    Image.new("RGB", (320, 200), (40 * i, 90, 160)).save(p)
    os.utime(p, (time.time() - 86400 + i * 3600,) * 2)
print("screenshots:", filepick.screenshots(), [p.name for p in filepick.find(filepick.which("the latest 5 screenshots"))])


class Host:
    replies: list = []

    def status(self, *a, **k): pass
    say = point = draw = clear_drawings = start_research = status
    def confirm(self, what, *a): print("      asked:", " ".join(what.split())[:170]); return True
    def ask(self, q): r = self.replies.pop(0) if self.replies else None; print("      asked:", q[:200].replace("\n", " / "), "->", r); return r
    def own_window(self, h): return False
    def target_window(self): return winapi.root_window(winapi.foreground_window())


host = Host()
agent, faults, count = am.Agent(Settings(), host), [], 0


def picture(name):
    try:
        screen.grab(winapi.Rect(0, 0, winapi.user32.GetSystemMetrics(0), winapi.user32.GetSystemMetrics(1))).save(OUT / f"upload-{name}.png")
    except Exception as error:
        print("no picture:", error)


def front(): return winapi.window_info(winapi.root_window(winapi.foreground_window()))
def told(): return state.get("log", [])


def seen():
    now = screen.observe(None)
    print("       window:", now.window.title[:60], now.window.class_name, now.window.process)
    print("       texts:", [t for _, t in now.texts][:12], "| boxes:", [(e.kind, e.value, e.editable) for e in now.elements if e.automation_id == "1148"])
    print("       list:", [(e.name[:24], e.selected) for e in now.elements if e.kind == "listitem"][-12:])
    print("       seen:", [(e.kind, e.name[:30], e.automation_id, (e.value or "")[:40], e.selected, e.rect.left, e.rect.top) for e in now.elements][-45:])
    return now


def say(words, test, wait=0.8):
    global count
    count += 1
    started = time.monotonic()
    result = agent.run(words, Control())
    took = time.monotonic() - started
    ends = time.monotonic() + 6  # the page tells it a moment later
    good = False
    time.sleep(wait)
    while not good and time.monotonic() < ends:
        try:
            good = bool(test(result))
        except Exception as error:
            print("      ", type(error).__name__, error)
            break
        time.sleep(0.3)
    print("OK  " if good else "FAIL", f"{took:4.1f} s  {words}  ->  {' '.join(result.summary.split())[:230]}", flush=True)
    if not good:
        print("       page:", told())
        faults.append(words)
        picture(f"fault{len(faults)}")
        seen()


browser = next(p for p in (pathlib.Path(os.environ[v]) / r"Microsoft\Edge\Application\msedge.exe" for v in ("ProgramFiles(x86)", "ProgramFiles") if v in os.environ) if p.exists())


def edge(path, title):
    state.clear()
    program = subprocess.Popen([str(browser), "--no-first-run", "--no-default-browser-check", f"--user-data-dir={tempfile.mkdtemp()}", "--window-size=1100,740", "--window-position=10,10", f"http://127.0.0.1:{server.server_port}{path}"])
    for _ in range(60):
        time.sleep(0.5)
        if window := next((w for w in winapi.app_windows() if title in w.title), None):
            break
    else:
        picture("no-window")
        sys.exit(f"FAIL no window: {[w.title for w in winapi.app_windows()]}")
    time.sleep(3)
    winapi.focus_window(window.hwnd)
    time.sleep(1)
    return program


def end(program):
    subprocess.run(["taskkill", "/T", "/F", "/PID", str(program.pid)], capture_output=True)
    time.sleep(1.5)


def step(action, label="", text=""):
    def answer(shown):
        found = re.findall(r'\[(\d+)\] [^\["]*"' + re.escape(label) + '"', shown[shown.index("SCREEN:"):]) if label else ["0"]
        if not found:
            raise AssertionError(f"{label!r} is not on the screen:\n{shown[-3000:]}")
        return {"seen": "", "action": action, "number": int(found[0]), "text": text}
    return answer


class Fixed:
    title, online = "fixed answers", False
    def __init__(self, answers): self.answers = list(answers)
    def warm_up(self, *a): pass
    def decide(self, messages, form, stop, most=0, deep=False):
        a = self.answers.pop(0)
        return a(messages[-1]["content"]) if callable(a) else a


shared = ["SHARED Screenshot (2).png|Happy new year everyone"]
for turn in (1, 2):  # twice: what goes right once may still be luck
    print(f"\n== step by step, {turn}")
    program = edge("/sites.html?p=leafgram", "Leafgram")
    say("click on create", lambda r: r.success)
    say("click on post", lambda r: "new post" in told())
    say("click on select from computer", lambda r: winapi.class_name(winapi.root_window(winapi.foreground_window())) == "#32770", 1.5)
    if turn == 1:
        picture("dialog")
        seen()
    say("go to screenshots", lambda r: "Screenshots" in r.summary and r.success)
    say("select the third latest screenshot", lambda r: "Screenshot (2).png" in r.summary and not any(x.startswith("file") for x in told()))
    if turn == 1:
        picture("selected")
    say("upload it", lambda r: "file Screenshot (2).png" in told())
    say("click on next", lambda r: r.success)
    say("click on next", lambda r: r.success)
    say("write the caption Happy new year everyone" if turn == 1 else "type Happy new year everyone in the caption", lambda r: told()[-1] == "caption Happy new year everyone")
    say("please post that", lambda r: r.success and [x for x in told() if x.startswith("SHARED")] == shared and "WRONG SHARE" not in told())
    end(program)

print("\n== the whole task in two sentences, with fixed answers instead of an AI")
program = edge("/sites.html?p=leafgram", "Leafgram")
mind = Fixed([step("click", "Create"), step("click", "Post"), step("click", "Select from computer"), step("click", "Next"), step("click", "Next"), step("type", "Write a caption...", "Happy new year everyone"), step("click", "Share"),
              {"done_1": "yes", "proof_1": "it is on the screen", "result": "The post is ready."}])
taskbrain.choose = lambda s: mind
say("write a post here with the third latest screenshot and the text Happy new year everyone", lambda r: r.success and "file Screenshot (2).png" in told() and not any(x.startswith("SHARED") for x in told()))
say("please post that", lambda r: r.success and [x for x in told() if x.startswith("SHARED")] == shared)
end(program)

print("\n== the file explorer")
say("go to the screenshots folder in the file explorer", lambda r: front().process == "explorer.exe" and "Screenshots" in front().title)
say("select the third latest screenshot", lambda r: any(e.selected and "Screenshot (2)" in e.name for e in screen.observe(None).elements))
say("go to screenshots in the file explorer and select the second latest screenshot", lambda r: any(e.selected and "Screenshot (7)" in e.name for e in screen.observe(None).elements))
picture("explorer")

say("select the latest two screenshots", lambda r: [n for e in screen.observe(None).elements if e.kind == "listitem" and e.selected and (n := e.name[12:13])] == ["5", "7"])
print("       in the list:", [(e.name, e.selected) for e in screen.observe(None).elements if e.kind == "listitem"][-12:])

print("\n== a page asks where the user is")
program = edge("/where", "Places")


def look(shown):
    print("       it saw:", shown[shown.index("SCREEN:"):][:900].replace("\n", " / "))
    return step("click", "Allow this time")(shown)


mind.answers = [step("click", "Use my current location"), look, step("click", "Yes"), {"done_1": "yes", "proof_1": "it is on the screen", "result": "The place was given."}, {"done_1": "yes", "proof_1": "it is on the screen", "result": "The place was given."}]
say("open the cinemas here, use my current location and tell me which one is the nearest", lambda r: any(re.search(r"^(?:KNOWS|NO [23])", w.title) for w in winapi.app_windows()))  # 1 is "not allowed"; 2 and 3: allowed, but this computer has no place
picture("location")
print("       windows:", [(w.title[:40], w.class_name) for w in winapi.app_windows()][:8])
end(program)
print(f"\n{count - len(faults)} of {count} right")
sys.stdout.flush()
os._exit(1 if faults else 0)
