"""Text by voice in the REAL Notepad and a REAL browser: write, take back, copy from … to …, paste, change.
It uses the real mouse, keyboard and clipboard: only for a computer that nobody works on, such as GitHub's.  python practice/real_text.py <folder for pictures>
What came out is read without Sky's own reading, straight from the window."""
import ctypes,os,pathlib,subprocess,sys,tempfile,time
root=pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0,str(root))
if sys.platform!="win32" or not (os.environ.get("GITHUB_ACTIONS") or os.environ.get("SKY_REAL")): sys.exit("this takes the mouse and the keyboard; set SKY_REAL=1 on a computer that nobody works on")
OUT=pathlib.Path(sys.argv[1] if len(sys.argv)>1 else "pictures"); OUT.mkdir(parents=True,exist_ok=True)
from skyagent import agent as am, inputs, screen, winapi
from skyagent.config import Settings
from skyagent.inputs import Control
u=ctypes.WinDLL("user32"); u.SendMessageW.argtypes=(ctypes.c_void_p,ctypes.c_uint,ctypes.c_size_t,ctypes.c_void_p); u.SendMessageW.restype=ctypes.c_ssize_t
CHILD=ctypes.WINFUNCTYPE(ctypes.c_int,ctypes.c_void_p,ctypes.c_void_p)
def notepad_text(hwnd):
    found=[]
    def each(h,_):
        name=ctypes.create_unicode_buffer(80); u.GetClassNameW(ctypes.c_void_p(h),name,80)
        if name.value in ("Edit","RichEditD2DPT"): found.append(h)
        return 1
    u.EnumChildWindows(ctypes.c_void_p(hwnd),CHILD(each),None)
    if not found: return None
    size=u.SendMessageW(found[0],0x0E,0,None); b=ctypes.create_unicode_buffer(size+2); u.SendMessageW(found[0],0x0D,size+1,b)
    return b.value.replace("\r\n","\n").replace("\r","\n")
class Host:
    replies=[]
    def status(s,*a,**k): pass
    say=point=draw=clear_drawings=start_research=status
    def confirm(s,what,*a): print("      asked:",what[:120]); return True
    def ask(s,q): print("      asked:",q[:300].replace("\n"," / ")); return s.replies.pop(0) if s.replies else None
    def own_window(s,h): return False
    def target_window(s): return winapi.root_window(winapi.foreground_window())
TEXT=["Rain is water that falls from clouds.","It is important for plants, animals and people. Farmers wait for it every year.","The history of rain gauges is long. The first one was made in Korea in 1441."]
PAGE="<!doctype html><meta charset=utf-8><title>Rain - practice chat</title><style>body{font:18px sans-serif;margin:30px}textarea{width:600px;height:60px}</style><nav><a href=#a>New chat</a> <a href=#b>Search chats</a></nav><h6>You said:</h6><p>What is rain?</p><h6>Assistant said:</h6><div>"+"".join(f"<p>{t}</p>" for t in TEXT)+"</div><button>Share</button><p><textarea aria-label='Ask anything'></textarea></p><p>The assistant can make mistakes.</p>"
folder=pathlib.Path(tempfile.mkdtemp()); (folder/"rain.html").write_text(PAGE,encoding="utf-8")
a=am.Agent(Settings(),Host()); faults=[]; n=0
def front(): return winapi.root_window(winapi.foreground_window())
def picture(name):
    try: screen.grab(winapi.Rect(0,0,winapi.user32.GetSystemMetrics(0),winapi.user32.GetSystemMetrics(1))).save(OUT/f"text-{name}.png")
    except Exception as e: print("no picture:",e)
def lines(t): return [" ".join(l.split()) for l in (t or "").replace("\r","\n").split("\n") if l.strip()]
def say(words,want=None,clip=None,process="",get=notepad_text):
    global n; n+=1; t=time.monotonic(); r=a.run(words,Control()); took=time.monotonic()-t; time.sleep(.3)
    got=get(front()) if want is not None else None; bad=[]
    if want is not None and lines(got)!=lines(want): bad.append(f"text is {got!r}, not {want!r}")
    if clip is not None and lines(inputs.clipboard_text())!=lines(clip): bad.append(f"clipboard is {inputs.clipboard_text()!r}, not {clip!r}")
    if process and winapi.window_info(front()).process!=process: bad.append(f"in front is {winapi.window_info(front()).process}")
    print("FAIL" if bad else "OK  ",f"{took:4.1f} s  {words}  ->  {r.summary[:170]}"); [print("      ",b) for b in bad]
    if bad: faults.append(words); picture(f"fault{len(faults)}")
def seen(_):  # the box of the page, as a screen reader gets it
    o=screen.observe(front()); return next((e.value for e in o.elements if "Ask anything" in e.name and e.editable),None)
def edge():
    for w in winapi.app_windows():
        if "practice chat" in w.title: winapi.focus_window(w.hwnd); time.sleep(.5); return True
    return False
say("write I will come tomorrow in Notepad","I will come tomorrow",process="notepad.exe")
if "I will come" not in (notepad_text(front()) or ""): picture("start")
o=screen.observe(front()); f=o.focused; print("      box:",f and (f.kind,f.name,f.value,f.rect,f.editable),"| text:",repr(o.focused_text),"| ranges:",type(screen.passage(front(),f)).__name__ if f else None)
say("write see you soon in Notepad","I will come tomorrow\nsee you soon")
say("remove it","I will come tomorrow")
say("put it back","I will come tomorrow\nsee you soon")
say("just go back or remove","I will come tomorrow")
say("start a new line and write It is ready","I will come tomorrow\nIt is ready")
say("replace tomorrow with on Monday","I will come on Monday\nIt is ready")
say("undo that","I will come tomorrow\nIt is ready")
say("write Dear team at the top","Dear team\nI will come tomorrow\nIt is ready")
say("move the last line to the top","It is ready\nDear team\nI will come tomorrow")
say("remove the word tomorrow","It is ready\nDear team\nI will come")
say("copy from dear team to the end",clip="Dear team\nI will come")
real,screen.passage=screen.passage,lambda *x:None  # a program that does not let its text be selected: with the keys
say("delete the first line","Dear team\nI will come"); say("replace the word team with friends","Dear friends\nI will come"); screen.passage=real
say("select everything after dear","Dear friends\nI will come")
say("copy that",clip="friends\nI will come")
browser=next((p for p in (pathlib.Path(os.environ[v])/r"Microsoft\Edge\Application\msedge.exe" for v in ("ProgramFiles(x86)","ProgramFiles") if v in os.environ) if p.exists()),None)
subprocess.Popen([str(browser),f"--user-data-dir={folder/'edge'}","--no-first-run","--no-default-browser-check","--window-size=1000,740",(folder/"rain.html").as_uri()])
ends=time.monotonic()+40
while not edge() and time.monotonic()<ends: time.sleep(1)
time.sleep(4); edge(); picture("page")
say("copy from it is important to the end",clip=None); print("      clipboard:",repr((inputs.clipboard_text() or "")[:400]))
edge(); say("copy the last answer",clip="\n".join(TEXT))
edge(); say("copy the last paragraph",clip=TEXT[2])
edge(); say("copy starting from it is important to in korea and paste it in a new notepad","It is important for plants, animals and people. Farmers wait for it every year.\nThe history of rain gauges is long. The first one was made in Korea",process="notepad.exe")
say("remove the last sentence","It is important for plants, animals and people. Farmers wait for it every year.\nThe history of rain gauges is long.")
edge(); say("type how much is it in the ask anything box","how much is it",get=seen)
say("remove that","",get=seen)
picture("end"); print(n-len(faults),"/",n); print("faults:",faults or "none")
subprocess.run(["taskkill","/f","/im","notepad.exe"],capture_output=True); subprocess.run(["taskkill","/f","/im","msedge.exe"],capture_output=True)
sys.exit(bool(faults))
