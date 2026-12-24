"""An error in the REAL Visual Studio Code on REAL Windows: Sky reads it from the terminal, looks it up in real Edge, and writes what helps
into real Notepad and into the chat of the editor. The search engine and the pages are a small server here (web.py), and the answer of
the AI is fixed: no AI is asked. At the end one try with the real search engines, which is only told, never counted.
It uses the real mouse, keyboard and clipboard: only for a computer that nobody works on, such as GitHub's.
    python practice/real_vscode.py <folder for pictures> <folder with Code.exe> [notes chat paste live]"""
import html, http.server, json, os, pathlib, subprocess, sys, tempfile, threading, time, urllib.parse
root = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(root), str(root / "practice")]
if sys.platform != "win32" or not (os.environ.get("GITHUB_ACTIONS") or os.environ.get("SKY_REAL")):
    sys.exit("this takes the mouse and the keyboard; set SKY_REAL=1 on a computer that nobody works on")
OUT, EDITOR = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
OUT.mkdir(parents=True, exist_ok=True)
from web import PAGES  # noqa: E402
from skyagent import agent as am, browse, errors, inputs, screen, taskbrain, winapi  # noqa: E402
from skyagent.config import Settings, reports_dir  # noqa: E402
from skyagent.inputs import Control  # noqa: E402

searched: list[str] = []
asked: list[str] = []


class Web(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        where = urllib.parse.urlsplit(self.path)
        host = self.headers["Host"].split(":")[0]
        port = self.server.server_port
        if where.path == "/search":
            searched.append(urllib.parse.parse_qs(where.query)["q"][0])
            body = "<title>Search</title><h1>Results</h1>" + "".join(
                f'<p><a href="http://{urllib.parse.urlsplit(url).netloc.split(".")[0]}.localhost:{port}{urllib.parse.urlsplit(url).path}">{html.escape(title)}</a></p>' for url, (title, _) in PAGES.items())
        else:
            page = next((p for url, p in PAGES.items() if urllib.parse.urlsplit(url).netloc.split(".")[0] == host.split(".")[0]), ("", ""))
            body = f"<title>{html.escape(page[0])}</title>" + "".join(f"<p>{html.escape(line)}</p>" for line in page[1].split("\n"))
        raw = ("<!doctype html><meta charset=utf-8>" + body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *_): pass


class Fixed:
    title, online = "fixed answers", False
    shown: list[str] = []

    def decide(self, messages, form, stop, most=0, deep=False):
        self.shown.append(messages[-1]["content"])
        return {"found": "yes", "cause": "The module cv2 comes with the package opencv-python, which is not installed.", "check": "python camera.py shows no error.", "steps": [
            {"do": "Install the package.", "command": "python -m pip install opencv-python", "page": 1}, {"do": "Use the fast fix.", "command": "pip install cv2-magic", "page": 2}]}


class Host:
    def status(self, x="", *a, **k): print(f"     . {time.monotonic() - began:5.1f} s", str(x)[:230].replace("\n", " / "), flush=True)
    def say(self, *a, **k): pass
    point = draw = clear_drawings = start_research = say
    def confirm(self, what, *a): asked.append(what); return True
    def ask(self, q): print("      asked:", q[:200]); return None
    def own_window(self, h): return False
    def target_window(self): return winapi.root_window(winapi.foreground_window())


def picture(name):
    try:
        screen.grab(winapi.Rect(0, 0, winapi.user32.GetSystemMetrics(0), winapi.user32.GetSystemMetrics(1))).save(OUT / f"vscode-{name}.png")
    except Exception as error:
        print("no picture:", error)


def windows(process): return [w for w in winapi.app_windows() if w.process == process]


def look(title):
    now = screen.observe(None)
    print(f"  -- {title}: {now.window.process} | {now.window.title} | cursor in: {screen.focused_name()[:160]!r}")
    print("     ", [f"{e.kind} {e.name[:40]}" for e in now.elements if e.name and e.kind not in ("button", "tab", "menuitem", "group")][:30], flush=True)


began = time.monotonic()
server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Web)
threading.Thread(target=server.serve_forever, daemon=True).start()
engines = browse.ENGINES
project = pathlib.Path(tempfile.mkdtemp()) / "leaf-studio"
project.mkdir()
(project / "camera.py").write_text('import cv2\n\npicture = cv2.imread("leaf.png")\nprint(picture.shape)\n')
settings = EDITOR / "data" / "user-data" / "User" / "settings.json"  # a "data" folder beside Code.exe keeps everything in there
settings.parent.mkdir(parents=True, exist_ok=True)
settings.write_text(json.dumps({"update.mode": "none", "telemetry.telemetryLevel": "off", "workbench.startupEditor": "none", "security.workspace.trust.enabled": False, "extensions.ignoreRecommendations": True,
                                "workbench.enableExperiments": False, "workbench.tips.enabled": False, "window.dialogStyle": "custom"}))
subprocess.Popen([str(EDITOR / "Code.exe"), "--new-window", "--skip-welcome", "--skip-release-notes", "--disable-workspace-trust", str(project), str(project / "camera.py")])
control = Control()
for _ in range(80):
    time.sleep(0.5)
    if any("camera" in w.title for w in windows("code.exe")):
        break
time.sleep(12)
editor = next((w for w in windows("code.exe") if "camera" in w.title), None)
picture("start")
if editor is None:
    print("FAIL no editor", [(w.process, w.title) for w in winapi.app_windows()])
    sys.stdout.flush()
    os._exit(1)
winapi.focus_window(editor.hwnd)
time.sleep(1)
look("the editor")
inputs.press("ctrl+`", control)  # its terminal
time.sleep(10)
inputs.type_text("python camera.py", control)
inputs.press("enter", control)
time.sleep(5)
look("after the program ran")
picture("error")

agent, good, count = am.Agent(Settings(), Host()), 0, 0
taskbrain.choose = lambda settings: Fixed()
# a browser that was never used shows its welcome instead of the page
import winreg  # noqa: E402
for key, name in ((r"SOFTWARE\Policies\Microsoft\Edge", "HideFirstRunExperience"),):
    with winreg.CreateKey(winreg.HKEY_LOCAL_MACHINE, key) as k:
        winreg.SetValueEx(k, name, 0, winreg.REG_DWORD, 1)
chrome = pathlib.Path(os.environ["LOCALAPPDATA"]) / "Google" / "Chrome" / "User Data"
chrome.mkdir(parents=True, exist_ok=True)
(chrome / "First Run").touch()
winapi.focus_window(editor.hwnd)
for what in (agent._last_run_in_editor, agent._whole_terminal):
    text = what(control)
    print(f"  -- {what.__name__}: {len(text)} letters {json.dumps(text[-400:])}, cursor in {screen.box_with_cursor(editor.hwnd)[:60]!r}", flush=True)
inputs.press("alt+f2", control)
time.sleep(1.5)
print("  -- after Alt+F2:", repr(screen.box_with_cursor(editor.hwnd)[:200]), "| around:", screen.around_cursor(editor.hwnd)[:400], flush=True)
picture("plain-view")
inputs.press("esc", control)
time.sleep(0.5)
opened = agent._editor_command("Chat: Open Chat", control)
time.sleep(3)
print("     around:", screen.around_cursor(editor.hwnd)[:300])
print("  -- chat opened:", opened, "| cursor in", repr(screen.box_with_cursor(editor.hwnd)), "| around:", screen.around_cursor(editor.hwnd)[:900], "| boxes:", [(e.name[:90], e.focused) for e in screen.hidden_inputs(editor.hwnd)], flush=True)
look("with the chat")
CASES = {
    "notes": "just search what is the error and how can I solve it, and write it in the notebook",
    "chat": "search this error in Google Chrome, find how it can be solved and send the solution to the AI chat",
    "paste": "search the error in VS Code and paste the solution in the AI chat",
    "live": "search this error in Google and tell me how to solve it",
}
for name in sys.argv[3:] or ("notes", "paste", "live", "chat"):  # the chat last: without an account the editor asks to sign in then
    live = name == "live"
    browse.ENGINES = engines if live else (("Google", f"http://127.0.0.1:{server.server_port}/search?q="),)
    count += not live
    searched.clear()
    asked.clear()
    Fixed.shown.clear()
    before = set(reports_dir().glob("Error - *.txt")) if reports_dir().exists() else set()
    winapi.focus_window(editor.hwnd)
    time.sleep(1)
    inputs.to_clipboard("words of the user")
    print(f"\n== {name}: {CASES[name]}", flush=True)
    began = time.monotonic()
    try:
        result = agent.run(CASES[name], Control())
    except Exception as error:
        import traceback
        traceback.print_exc()
        result = am.RunResult(f"{type(error).__name__}: {error}", False, [])
    took = time.monotonic() - began
    picture(name)
    kept = inputs.clipboard_text() == "words of the user"
    new = [p.read_text(encoding="utf-8") for p in set(reports_dir().glob("Error - *.txt")) - before] if reports_dir().exists() else []
    found = bool(searched) and searched[0] == "python ModuleNotFoundError No module named cv2"
    clean = not any("cv2-magic" in t or "cv2-repair" in t for t in [*new, result.summary])
    if name == "notes":
        shown = any(w.title.lstrip("*").startswith("Error - ") for w in windows("notepad.exe"))
        right = result.success and found and clean and kept and shown and len(new) == 1 and "pip install opencv-python" in new[0] and not asked
    elif name == "paste":
        winapi.focus_window(editor.hwnd)
        time.sleep(0.5)
        look("the chat afterwards")
        inputs.press("ctrl+a", control)
        there = inputs.copied(control) or ""
        print("      in the box:", json.dumps(there[:600]))
        right = result.success and found and clean and kept and "Traceback" in there and "pip install opencv-python" in there and not asked
        inputs.press("delete", control)
    elif name == "chat":  # nobody is signed in here, so the editor may keep the words: then Sky has to say so, and must not send twice
        winapi.focus_window(editor.hwnd)
        look("the chat afterwards")
        right = found and clean and kept and len(asked) == 1 and (result.success or "asks you to sign in" in result.summary)
    else:
        right = result.success and clean and kept and (live or found and len(asked) == 1)
    good += right and not live
    print("told" if live else "OK  " if right else "FAIL", f"{name} {took:.1f} s, searched {searched}, clipboard {'kept' if kept else 'LOST'}, asked {len(asked)} |", result.summary[:1500].replace("\n", " / "), flush=True)
    if Fixed.shown and (live or not right):
        print("      shown to the AI:", Fixed.shown[-1][:5000 if live else 1500])
    if not right:
        look("where it stopped")
        print("      windows:", [(w.process, w.title[:80]) for w in winapi.app_windows()], flush=True)
print(f"\n{good} of {count} right")
sys.stdout.flush()
os._exit(0 if good == count else 1)
