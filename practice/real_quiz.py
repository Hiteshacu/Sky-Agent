"""A practice quiz on REAL Windows, in real Edge, with the real mouse: is every answer clicked, and how long does a question take?
The page is practice/quiz.html from a server here. The AI is replaced by fixed answers that take one second each, so nothing leaves this computer
and the seconds show what Sky itself needs. Only for a computer that nobody works on, such as GitHub's.
    python practice/real_quiz.py <folder for pictures> [names of runs]
The runs "card …" are in Chrome as people have it: without the switch that makes a browser tell every program what is on its pages. It begins to tell
that when a program asks for the first time, so the first look may find nothing."""
import http.server, json, os, pathlib, re, shutil, subprocess, sys, tempfile, threading, time
root = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root))
if sys.platform != "win32" or not (os.environ.get("GITHUB_ACTIONS") or os.environ.get("SKY_REAL")):
    sys.exit("this takes the mouse and the keyboard; set SKY_REAL=1 on a computer that nobody works on")
OUT = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "pictures")
OUT.mkdir(parents=True, exist_ok=True)
from skyagent import agent as am, apps, inputs, screen, taskbrain, winapi  # noqa: E402
try: from skyagent import quiz  # noqa: E402
except ImportError: quiz = None  # an old copy, to compare with
from skyagent.config import Settings  # noqa: E402
from skyagent.inputs import Control  # noqa: E402

HTML = (root / "practice" / "quiz.html").read_text(encoding="utf-8")
QUESTIONS = re.findall(r"\['([^']{12,})',\[", HTML)
RIGHT = ["Pine", "89", "5", "The roots", "10", "True", "True", "21", "Syrup", "Carbon dioxide", "5", "Arborist"]
FILM = "See, I will be giving you a task. Okay, read this question, take the correct answer, click the correct answer and then click next, like that answer all the 12 questions"
TEN = "okay, see, you can see the screen, right? I want you to read the question, pick the correct answer, okay? Like that answer from one to ten questions"
RUNS = [("buttons", "how=buttons", FILM, 12), ("plain", "how=plain", FILM, 12), ("radio", "how=radio", FILM, 12), ("open", "how=open", FILM, 12), ("ten", "how=buttons&of=25", TEN, 10), ("all", "how=radio&all=1", "answer all the questions on this page", 12),
        ("marks", "how=plain&marks=1", FILM, 12), ("skip", "how=buttons&skip=1", FILM, 12), ("rest", "how=buttons", "and like that only answer all the questions", 12)]  # marks: the page shows at once what was right, and two answers are wrong on purpose; skip: question 3 cannot be answered
CARD = "please read the question and take the correct answer and like that only answer all the twenty five questions."
RUNS = [*((f"card {k}", f"look=card&kind={k}&from=5", CARD, 8) for k in ("button", "box", "radio", "role")), *RUNS]
if len(sys.argv) > 2: RUNS = [r for r in RUNS if r[0].split()[0] in sys.argv[2:]]
THINKS = 1.0
log: list[str] = []


class Server(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        raw = HTML.encode()
        self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.send_header("Content-Length", str(len(raw))); self.end_headers(); self.wfile.write(raw)

    def do_POST(self):
        log[:] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))["log"]; self.send_response(204); self.end_headers()

    def log_message(self, *_): pass


class Fixed:
    title = where = "fixed answers"; online = False; model = ""; service = "laptop"; asked = 0
    def decide(self, messages, form, stop, most=0, deep=False):
        Fixed.asked += 1
        told = messages[-1]["content"]; time.sleep(THINKS)
        if "answer" not in form["properties"]: raise am.GroqError("this went to the general way: " + told[:80])
        choices = json.loads(told[told.index("{"):told.index("}}") + 2])["choices"]
        if name == "skip" and "In the picture" in told: return {"work": "", "why": "", "answer": "?", "sure": "no"}
        for q, right in zip(QUESTIONS, RIGHT):
            if name == "marks" and q[:28] in told and right in ("89", "Syrup"): right = "91" if right == "89" else "Rubber"
            if q[:28] in told: return {"work": "", "answer": next(k for k, v in choices.items() if v == right), "sure": "yes"}
        raise am.GroqError("unknown question: " + told[:200])


class Host:
    def status(self, text="", *a, **k):
        if name.startswith("card"): print(f"      {time.monotonic() - began:5.1f} s  {str(text)[:90]}", flush=True)
    def quiet(self, *a, **k): pass
    say = point = draw = clear_drawings = start_research = quiet
    def confirm(self, what, *a): print("      asked:", " ".join(what.split())[:170]); return True
    def ask(self, q): print("      asked:", q[:200].replace("\n", " / ")); return None
    def own_window(self, h): return bool(h) and winapi.window_pid(h) == winapi.own_process_id()
    def target_window(self): return edge


taskbrain.choose = lambda s: Fixed()
server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Server)
threading.Thread(target=server.serve_forever, daemon=True).start()
edge, faults = 0, []


def picture(name):
    try:
        screen.grab(winapi.Rect(0, 0, winapi.user32.GetSystemMetrics(0), winapi.user32.GetSystemMetrics(1))).save(OUT / f"quiz-{name}.png")
    except Exception as error:
        print("no picture:", error)


for name, q, said, many in RUNS:
    log.clear(); Fixed.asked = 0
    for again in (False, True):  # the first start of a browser on a fresh machine can take longer than this
        folder = tempfile.mkdtemp()
        browser = subprocess.Popen([apps.browser_exe("chrome" if name.startswith("card") else "edge"), "--no-first-run", "--no-default-browser-check", f"--user-data-dir={folder}", *([] if name.startswith("card") else ["--force-renderer-accessibility"]), "--start-maximized", "--new-window", f"http://127.0.0.1:{server.server_port}/?{q}"])
        edge, ends = 0, time.monotonic() + 40
        while not edge and time.monotonic() < ends:
            time.sleep(0.5)
            edge = next((w.hwnd for w in winapi.app_windows() if w.title.startswith("Tree Questions")), 0)
        if edge:
            break
        picture(f"{name}-not-open"); print("     ", name, "the browser did not open", "again" if again else "in 40 s, once more"); browser.kill()
    if not edge:
        faults.append(name); print("FAIL", name, "the browser did not open"); continue
    winapi.focus_window(edge); time.sleep(2.5)
    agent = am.Agent(Settings(), Host())
    if name == "card button" and quiz:  # what a program sees from the first look on
        t0 = time.monotonic()
        for _ in range(8):
            t1 = time.monotonic(); p = screen.whole(edge); print(f"   look at {t1 - t0:.2f} s took {time.monotonic() - t1:.2f} s: {len(p[0].flow) if p else None} things, {len(quiz.questions(p[0])) if p else 0} question(s)", flush=True); time.sleep(0.2)
    began = time.monotonic(); page = None if not quiz or name.startswith("card") and name != "card button" else screen.whole(edge); looked = time.monotonic() - began
    seen = quiz.questions(page[0]) if page else []
    print(f"-- {name}: the whole page in {looked:.2f} s, {len(page[0].flow) if page else 0} things, {len(seen)} question(s): {[(f.question.text[:40], [e.name for e in f.question.options], f.question.options[-1].rect.bottom, bool(f.picture)) for f in seen[:2]]}")
    if page and not seen:
        print("     ", [(e.kind, e.name[:30], e.rect.top) for e in page[0].flow[:60]])
    began, spent = time.monotonic(), {}

    def timed(place, what):
        """How long is spent in this part? Printed at the end: what is slow on real Windows is not slow elsewhere."""
        old = getattr(place, what)
        def new(*a, **k):
            t = time.monotonic()
            try: return old(*a, **k)
            finally: n, s = spent.get(what, (0, 0.0)); spent[what] = n + 1, s + time.monotonic() - t
        setattr(place, what, new)
        return lambda: setattr(place, what, old)
    back = [timed(*x) for x in (() if not quiz else ((screen, "whole"), (screen, "observe"), (screen, "grab"), (inputs, "click"), (inputs, "scroll"), (inputs, "move_to"), (quiz._Run, "look"), (quiz._Run, "ask"), (quiz._Run, "bring"), (quiz, "_rest"), (quiz._Run, "still"), (quiz._Run, "shot"), (quiz._Run, "painted"), (quiz._Run, "hit"), (quiz._Run, "choose"), (quiz._Run, "following"), (quiz._Run, "picture_of"), (quiz, "questions")))]
    try:
        said_back = agent.run(said, Control()).summary
    except Exception as error:
        said_back = f"{type(error).__name__}: {error}"
    took = time.monotonic() - began
    for undo in back: undo()
    time.sleep(0.5); picture(name)
    first = 5 if name.startswith("card") else 1
    given = {int(x.split(" ", 1)[0][1:]): x.split(" ", 1)[1] for x in log if re.match(r"q\d", x)}
    good = sum(given.get(n) == RIGHT[n - 1] for n in range(first, first + many))
    bad = [x for x in log if x.startswith(("WRONG", "HINT", "BACK", "HANDED", "LOG IN"))]
    ok = good == many and not bad and len(given) == many
    if name == "marks": ok = good == 10 and "10 as right and 2 as wrong: 2 should be B, 9 should be B" in said_back
    if name == "skip": ok = good == 11 and not bad and "I left 3 open" in said_back
    if not ok: faults.append(name)
    print("OK  " if ok else "FAIL", f"{name:8} right {good}/{many} | {took:.1f} s, {took / many:.2f} s a question, {took / many - THINKS * Fixed.asked / many * (name != 'all'):.2f} s of it without the AI | {bad} | {said_back[:300]}", flush=True)
    print("      spent:", ", ".join(f"{k} {n}x {s:.1f}s" for k, (n, s) in sorted(spent.items(), key=lambda x: -x[1][1])), flush=True)
    if not ok:
        print("     ", log[-12:])
        now = screen.whole(edge) if quiz else None
        if now:
            print("      visible:", now[1], "questions:", [(f.question.number, f.question.text[:50], [(e.name, e.rect.top, e.selected) for e in f.question.options]) for f in quiz.questions(now[0])][:3])
            print("      flow:", [(e.kind, e.name[:26], e.rect.left, e.rect.top, e.rect.bottom) for e in now[0].flow[:40]])
    winapi.user32.PostMessageW(edge, 0x0010, 0, 0); time.sleep(1.5)
    if browser.poll() is None: browser.terminate()
    shutil.rmtree(folder, ignore_errors=True)
print("faults:", faults or "none")
os._exit(1 if faults else 0)
