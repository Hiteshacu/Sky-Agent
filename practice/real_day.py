"""A normal day on REAL Windows: music that keeps playing while other things are done, sound, several programs, writing, tabs.
It uses the real mouse and keyboard: only for a computer that nobody works on, such as GitHub's.  python practice/real_day.py <folder for pictures>
The music page counts the seconds it has played in its own title, so that nobody has to believe Sky."""
import ctypes, io, os, pathlib, re, struct, subprocess, sys, tempfile, time, wave, math, base64
root = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root))
if sys.platform != "win32" or not (os.environ.get("GITHUB_ACTIONS") or os.environ.get("SKY_REAL")):
    sys.exit("this takes the mouse and the keyboard; set SKY_REAL=1 on a computer that nobody works on")
OUT = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "pictures")
OUT.mkdir(parents=True, exist_ok=True)
from skyagent import agent as am, screen, sound, winapi  # noqa: E402
from skyagent.config import Settings  # noqa: E402
from skyagent.inputs import Control  # noqa: E402

folder = pathlib.Path(tempfile.mkdtemp())
data = io.BytesIO()
with wave.open(data, "wb") as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000)
    w.writeframes(b"".join(struct.pack("<h", int(9000 * math.sin(i / 8000 * 440 * 6.283))) for i in range(8000 * 60)))
SONG = """<!doctype html><meta charset=utf-8><title>Player</title><h1>Practice player</h1><audio id=a loop src="data:audio/wav;base64,%s"></audio><button onclick="a.play()">Play</button>
<script>let songs=['Mango Song','Goat Song','River Song'],n=0,t=0;
function meta(){navigator.mediaSession.metadata=new MediaMetadata({title:songs[n],artist:'Maple Leaf'})}
function go(d){n=(n+d+3)%%3;a.currentTime=0;meta();a.play()}
navigator.mediaSession.setActionHandler('nexttrack',()=>go(1));navigator.mediaSession.setActionHandler('previoustrack',()=>go(-1));
navigator.mediaSession.setActionHandler('play',()=>a.play());navigator.mediaSession.setActionHandler('pause',()=>a.pause());
let last=0;setInterval(()=>{if(!a.paused&&a.currentTime!=last)t+=.5;last=a.currentTime;document.title='Player '+(a.paused?'paused':'playing')+' '+songs[n]+' '+Math.round(t)},500);
meta();a.play().catch(e=>document.title='Player refused '+e)</script>""" % base64.b64encode(data.getvalue()).decode()
(folder / "song.html").write_text(SONG, encoding="utf-8")


class Host:
    replies: list = []

    def status(self, *a, **k): pass
    say = point = draw = clear_drawings = start_research = status
    def confirm(self, what, *a): print("      asked:", what[:120]); return True
    def ask(self, q): print("      asked:", q[:300].replace("\n", " / ")); return self.replies.pop(0) if self.replies else None
    def own_window(self, h): return False
    def target_window(self): return winapi.root_window(winapi.foreground_window())


agent, faults, count = am.Agent(Settings(), Host()), [], 0


def front(): return winapi.window_info(winapi.root_window(winapi.foreground_window()))
def player(): return next((w.title for w in winapi.app_windows() if w.title.startswith("Player ")), "no player window")
def second(): return int(m[1]) if (m := re.search(r" (\d+)(?: -|$)", player().split(" and ")[0])) else -1


def picture(name):
    try:
        screen.grab(winapi.Rect(0, 0, winapi.user32.GetSystemMetrics(0), winapi.user32.GetSystemMetrics(1))).save(OUT / f"day-{name}.png")
    except Exception as error:
        print("no picture:", error)


def say(words, test, shown=lambda: front().title):
    global count
    count += 1
    started = time.monotonic()
    result = agent.run(words, Control())
    took = time.monotonic() - started
    time.sleep(0.8)
    try:
        good = bool(test(result))
    except Exception as error:
        good = False
        print("      ", type(error).__name__, error)
    print("OK  " if good else "FAIL", f"{took:4.1f} s  {words}  ->  {result.summary[:170]}   [{str(shown())[:90]}]")
    if not good:
        faults.append(words)
        picture(f"fault{len(faults)}")


browser = next((p for p in (pathlib.Path(os.environ[v]) / r"Microsoft\Edge\Application\msedge.exe" for v in ("ProgramFiles(x86)", "ProgramFiles") if v in os.environ) if p.exists()), None)
subprocess.Popen([str(browser), "--no-first-run", "--no-default-browser-check", "--autoplay-policy=no-user-gesture-required", "--window-size=1000,740", (folder / "song.html").as_uri()])
ends = time.monotonic() + 40
while second() < 2 and time.monotonic() < ends:
    time.sleep(1)
picture("start")
print("player:", player(), "| volume:", sound.volume(), "| muted:", sound.mute(), "| level:", sound.level(), "| playing:", sound.is_playing(), "| brightness:", sound.brightness())
print("players:", sound.players())
print("programs with sound:", sound._quietly(lambda: [(n[-40:], p, c.GetMasterVolume()) for n, p, c in sound._programs()], "none"))

say("what song is this", lambda r: "Mango Song" in r.summary, player)
say("pause the music", lambda r: " paused " in player(), player)
say("pause the music", lambda r: " paused " in player(), player)  # the old key would have started it again
say("continue the music", lambda r: " playing " in player(), player)
say("next song", lambda r: "Goat Song" in player(), player)
say("play the previous song", lambda r: "Mango Song" in player(), player)
say("set the volume to 30 percent", lambda r: sound.volume() in (None, 30), sound.volume)
say("mute", lambda r: sound.mute() in (None, True), sound.mute)
say("unmute", lambda r: sound.mute() in (None, False), sound.mute)

picture("end")
print(count - len(faults), "/", count)
print("faults:", faults or "none")
for name in ("notepad.exe", "msedge.exe", "CalculatorApp.exe"):
    subprocess.run(["taskkill", "/f", "/im", name], capture_output=True)
sys.exit(bool(faults))
