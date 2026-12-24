"""Working inside a chat with an AI on REAL Windows: a made-up chat in real Edge, and in a window of Electron, which the programs of
Claude, ChatGPT, Slack, Discord and VS Code are built with. No AI is asked and nothing leaves this computer.
It uses the real mouse and keyboard: only for a computer that nobody works on, such as GitHub's.
    python practice/real_chat.py <folder for pictures> [electron.exe]
What happened is told by the page itself to a small server here, not by Sky."""
import functools, http.server, json, os, pathlib, re, subprocess, sys, tempfile, threading, time
root = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root))
if sys.platform != "win32" or not (os.environ.get("GITHUB_ACTIONS") or os.environ.get("SKY_REAL")):
    sys.exit("this takes the mouse and the keyboard; set SKY_REAL=1 on a computer that nobody works on")
OUT = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "pictures")
OUT.mkdir(parents=True, exist_ok=True)
from skyagent import agent as am, inputs, screen, winapi  # noqa: E402
from skyagent.config import Settings  # noqa: E402
from skyagent.inputs import Control  # noqa: E402

state: dict = {}


class Server(http.server.SimpleHTTPRequestHandler):
    def do_POST(self):
        new = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if new["n"] > state.get("n", 0):  # they may overtake each other
            state.clear()
            state.update(new)
        self.send_response(204)
        self.end_headers()

    def log_message(self, *_): pass


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Server, directory=str(root / "practice")))
threading.Thread(target=server.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{server.server_port}/chat.html"


class Host:
    replies: list = []
    yes = True

    def status(self, *a, **k): pass
    say = point = draw = clear_drawings = start_research = status
    def confirm(self, what, *a): print("      asked:", " ".join(what.split())[:170]); return self.yes
    def ask(self, q): print("      asked:", q[:200].replace("\n", " / ")); return self.replies.pop(0) if self.replies else None
    def own_window(self, h): return False
    def target_window(self): return winapi.root_window(winapi.foreground_window())


host = Host()
agent, faults, count = am.Agent(Settings(), host), [], 0


def picture(name):
    try:
        screen.grab(winapi.Rect(0, 0, winapi.user32.GetSystemMetrics(0), winapi.user32.GetSystemMetrics(1))).save(OUT / f"chat-{name}.png")
    except Exception as error:
        print("no picture:", error)


def say(words, test, wait=0.6):
    global count
    count += 1
    started = time.monotonic()
    result = agent.run(words, Control())
    took = time.monotonic() - started
    time.sleep(wait)
    try:
        good = bool(test(result, state))
    except Exception as error:
        good = False
        print("      ", type(error).__name__, error)
    print("OK  " if good else "FAIL", f"{took:4.1f} s  {words}  ->  {' '.join(result.summary.split())[:150]}")
    if not good:
        print("       page:", {k: v for k, v in state.items() if v and k != "n"}, "| front:", winapi.window_info(winapi.root_window(winapi.foreground_window())).title[:60])
        faults.append(words)
        picture(f"fault{len(faults)}")
        now = screen.observe(None)
        print("       seen:", [(e.kind, e.name[:30], e.rect.left, e.rect.top) for e in now.elements][:26], "| texts:", [(t[:30], r.left, r.top) for r, t in now.texts][:14])


def answered(seconds=8):
    until = time.monotonic() + seconds
    while time.monotonic() < until and len(state.get("answers", [])) < len(state.get("sent", [])):
        time.sleep(0.2)


def round_of(name):
    say(f"ask {name} what is rain", lambda r, s: r.success and s["sent"] == ["what is rain"] and s["box"] == "")
    answered()
    say("read me the last answer", lambda r, s: r.summary == s["answers"][-1])
    say("ask it to make the answer shorter and read me the answer", lambda r, s: s["sent"][-1] == "make the answer shorter" and r.summary == s["answers"][-1] and s["answers"][-1].startswith("Answer 2"))
    say(f"type hello there, how are you in {name}", lambda r, s: s["box"] == "hello there, how are you" and len(s["sent"]) == 2)
    say("start a new chat", lambda r, s: s["fresh"] == 1 and s["box"] == "")
    host.yes = False
    say(f"ask {name} who made the first boat", lambda r, s: len(s["sent"]) == 2 and not r.success and "boat" in s["box"])
    host.yes = True
    say("new conversation", lambda r, s: s["fresh"] == 2)
    say("open the chat about the lake", lambda r, s: s["opened"] == "Trip to the lake")
    say("open my last chat", lambda r, s: s["opened"] == "Why rain falls")
    host.replies = ["the one in Peru"]
    say("open the chat about rain", lambda r, s: s["opened"] == "Rain in Peru")
    host.replies = []
    say("close the sidebar", lambda r, s: s["bar"] is False)
    say("open the sidebar", lambda r, s: s["bar"] is True)
    say("change the model", lambda r, s: s["models"] is True)
    say("click on large", lambda r, s: s["model"] == "large")
    say("attach a file", lambda r, s: s["went"][-1] == "files")
    say("go to projects", lambda r, s: s["went"][-1] == "projects")
    say(f"open settings in {name}", lambda r, s: s["went"][-1] == "settings")
    say(f"ask {name} for a list of rivers and copy the answer", lambda r, s: s["sent"][-1] == "give me a list of rivers" and (inputs.clipboard_text() or "").strip() == s["answers"][-1].strip())
    say("regenerate the answer", lambda r, s: s["went"][-1] == "retry")
    time.sleep(3)
    subprocess.Popen(["notepad.exe"])
    time.sleep(2.5)
    say(f"ask {name} to tell a long story", lambda r, s: s["sent"][-1] == "tell a long story")
    say("stop generating", lambda r, s: s["stopped"] == 1)
    say("search my chats for the lake", lambda r, s: s["search"] == "the lake")


where = [("Edge, plain box", "ChatGPT", "box=plain&speakers=1"), ("Edge, rich box, nobody is named", "Claude", "box=rich&speakers=0")]
browser = next((p for p in (pathlib.Path(os.environ[v]) / r"Microsoft\Edge\Application\msedge.exe" for v in ("ProgramFiles(x86)", "ProgramFiles") if v in os.environ) if p.exists()), None)
electron = pathlib.Path(sys.argv[2]) if len(sys.argv) > 2 else None
if electron and electron.exists():
    where.append(("Electron, rich box", "Claude", "box=rich&speakers=1"))
for title, name, how in where * 2:  # twice: what goes right once may still be luck
    print(f"\n== {title}: {name}")
    state.clear()
    address = f"{URL}?name={name}&{how}"
    if title.startswith("Electron"):
        app = pathlib.Path(tempfile.mkdtemp())
        (app / "package.json").write_text('{"name":"chat","main":"main.js"}')
        (app / "main.js").write_text(f"const {{app,BrowserWindow}}=require('electron');app.whenReady().then(()=>{{const w=new BrowserWindow({{width:1100,height:740}});w.setMenu(null);w.loadURL({json.dumps(address)})}});")
        program = subprocess.Popen([str(electron), str(app)])
    else:
        program = subprocess.Popen([str(browser), "--no-first-run", "--no-default-browser-check", f"--user-data-dir={tempfile.mkdtemp()}", "--window-size=1100,740", "--window-position=10,10", f"--app={address}" if "rich" in how else address])
    for _ in range(60):
        time.sleep(0.5)
        if state:
            break
    time.sleep(3)
    window = next((w for w in winapi.app_windows() if re.search(rf"\b{name}\b", w.title)), None)
    if window is None:
        print("FAIL no window:", [w.title for w in winapi.app_windows()])
        faults.append(title)
        picture(f"none{len(faults)}")
        continue
    winapi.focus_window(window.hwnd)
    time.sleep(1)
    picture(f"start-{len(faults)}-{name}")
    round_of(name)
    subprocess.run(["taskkill", "/T", "/F", "/PID", str(program.pid)], capture_output=True)
    winapi.user32.PostMessageW(window.hwnd, 0x10, 0, 0)
    time.sleep(2)
print(f"\n{count - len(faults)} of {count} right")
sys.stdout.flush()
os._exit(1 if faults else 0)
