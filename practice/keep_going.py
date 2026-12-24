"""Starts the real program and checks that it goes on: python practice/keep_going.py <folder for the picture> [seconds] [path of the exe]
Without a path it starts "python -m skyagent". It clicks nothing and asks no AI. Only for a computer that nobody works on."""
import ctypes,os,pathlib,subprocess,sys,time
from ctypes import wintypes
root=pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0,str(root))
OUT=pathlib.Path(sys.argv[1]); OUT.mkdir(parents=True,exist_ok=True); LONG=int(sys.argv[2]) if len(sys.argv)>2 else 60
EXE=sys.argv[3] if len(sys.argv)>3 else ""
START=[EXE] if EXE else [sys.executable,"-m","skyagent"]
data=pathlib.Path(os.environ["LOCALAPPDATA"])/"Sky Agent" if EXE else root/"data"
log=data/"logs"/"crash.log"; os.environ["SKY_QUIET"]="1"
kernel=ctypes.WinDLL("kernel32",use_last_error=True); kernel.OpenProcess.restype=wintypes.HANDLE
def inner():  # the numbers and memory (MB) of the processes that show the window
    out=subprocess.run(["powershell","-NoProfile","-Command","Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*--inside*' -and $_.Name -notlike 'powershell*' } | ForEach-Object { \"$($_.ProcessId) $([math]::Round($_.WorkingSetSize/1MB))\" }"],capture_output=True,text=True).stdout.split()
    return dict(zip(map(int,out[::2]),map(int,out[1::2])))
def wait(good,seconds):
    ends=time.monotonic()+seconds
    while time.monotonic()<ends:
        if good(found:=inner()): return found
        time.sleep(1)
    return inner()
faults=[]; began=time.monotonic(); first=subprocess.Popen(START,cwd=None if EXE else root)
one=wait(lambda f: len(f)>=1,60); print(f"started after {time.monotonic()-began:.1f} s:",one)
if not one: faults.append("it did not start")
time.sleep(15); early=inner()
again=subprocess.run(START,cwd=None if EXE else root,timeout=60); time.sleep(3)
print("second start:",again.returncode,inner().keys())
if inner().keys()!=early.keys(): faults.append("a second start made a second copy, or ended the first one")
from skyagent import screen,winapi
screen.grab(winapi.virtual_screen() if hasattr(winapi,"virtual_screen") else winapi.Rect(0,0,winapi.user32.GetSystemMetrics(0),winapi.user32.GetSystemMetrics(1))).save(OUT/"first-start.png")
if "--show" in sys.argv:  # small, in the log: it can be read where pictures of the workflow cannot be loaded
    import base64,io
    from PIL import Image
    small=Image.open(OUT/"first-start.png").convert("RGB"); small.thumbnail((1100,1100)); b=io.BytesIO(); small.save(b,"JPEG",quality=45); words=base64.b64encode(b.getvalue()).decode()
    print("picture:"); print("\n".join(words[i:i+4000] for i in range(0,len(words),4000))); print("end of picture")
for pid in list(inner())[:1]:  # end it the way Windows does after a crash
    handle=kernel.OpenProcess(1,False,pid); kernel.TerminateProcess(wintypes.HANDLE(handle),0xC0000005)
    new=wait(lambda f: f and pid not in f,40); print("after a crash:",new)
    if not new or pid in new: faults.append("it did not start again after a crash")
sizes=[]; ends=time.monotonic()+LONG
while time.monotonic()<ends:
    time.sleep(10); now=inner(); sizes.append(sum(now.values()))
    if not now or first.poll() is not None: faults.append("it ended by itself"); break
print("memory in MB:",sizes)
if len(sizes)>8 and sizes[-1]>sizes[len(sizes)//2]*1.3+30: faults.append("its memory grows")
subprocess.run(["taskkill","/f","/t","/pid",str(first.pid)],capture_output=True); time.sleep(2)
if inner(): faults.append("something of it is left")
words=log.read_text(encoding="utf-8",errors="replace") if log.exists() else ""; print("crash.log:\n"+words)
notes=[x for x in words.splitlines() if " at " in x and ": " in x]
faults+=[f"fault inside: {x}" for x in notes]
if "0xc0000005" not in words: faults.append("the crash is not in crash.log")
print("faults:",faults or "none"); sys.exit(bool(faults))
