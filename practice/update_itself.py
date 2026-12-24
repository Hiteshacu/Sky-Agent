"""Does an installed copy update itself? On real Windows, with two real installers and a server on this PC:
python practice/update_itself.py key                       makes a pair of keys for this check only and writes skyagent/product.json (first version)
python practice/update_itself.py next                      the same with a higher version
python practice/update_itself.py run <old.exe> <new.exe>   installs the old one and watches. Only for a computer that nobody works on."""
import base64,ctypes,hashlib,http.server,json,os,pathlib,subprocess,sys,threading,time
from ctypes import wintypes
root=pathlib.Path(__file__).resolve().parent.parent; sys.path.insert(0,str(root))
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
INFO=root/"skyagent"/"product.json"; KEY=root/"dist"/"check-key.txt"; AT="http://127.0.0.1:8765"; OLD,NEW="0.16.0","0.16.1"
if sys.argv[1] in ("key","next"):
    KEY.parent.mkdir(exist_ok=True)
    if sys.argv[1]=="key": KEY.write_text(base64.b64encode(Ed25519PrivateKey.generate().private_bytes_raw()).decode())
    secret=Ed25519PrivateKey.from_private_bytes(base64.b64decode(KEY.read_text()))
    INFO.write_text(json.dumps({"updates":AT+"/update.json","update_key":base64.b64encode(secret.public_key().public_bytes_raw()).decode(),"version":OLD if sys.argv[1]=="key" else NEW})); sys.exit()
old,new=map(pathlib.Path,sys.argv[2:4]); secret=Ed25519PrivateKey.from_private_bytes(base64.b64decode(KEY.read_text())); raw=new.read_bytes()
data=pathlib.Path(os.environ["LOCALAPPDATA"])/"Sky Agent"; exe=pathlib.Path(os.environ["LOCALAPPDATA"])/"Programs"/"Sky Agent"/"SkyAgent.exe"; state=data/"updates"/"state.json"
os.environ["SKY_QUIET"]="1"; asked=[]; note=[b""]
class Place(http.server.BaseHTTPRequestHandler):
    def log_message(self,*_): pass
    def do_GET(self):
        asked.append(self.path); body=note[0] if self.path=="/update.json" else raw
        self.send_response(200); self.send_header("Content-Length",str(len(body))); self.end_headers(); self.wfile.write(body)
threading.Thread(target=http.server.ThreadingHTTPServer(("127.0.0.1",8765),Place).serve_forever,daemon=True).start()
def publish(by):
    text=json.dumps({"app":"Sky Agent","version":NEW,"url":AT+"/setup.exe","size":len(raw),"sha256":hashlib.sha256(raw).hexdigest(),"notes":"Maple Leaf"})
    note[0]=json.dumps({"signed":text,"signature":base64.b64encode(by.sign(text.encode())).decode()}).encode(); asked.clear()
def shell(command): return subprocess.run(["powershell","-NoProfile","-Command",command],capture_output=True,text=True).stdout.strip()
def version(): return shell(f"(Get-Item '{exe}').VersionInfo.FileVersion") if exe.exists() else ""
def inner(): return [int(x) for x in shell("Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*--inside*' -and $_.Name -eq 'SkyAgent.exe' } | ForEach-Object { $_.ProcessId }").split()]
def until(good,seconds):
    ends=time.monotonic()+seconds
    while time.monotonic()<ends:
        if good(): return True
        time.sleep(1)
    return False
def end(): subprocess.run(["taskkill","/f","/t","/im","SkyAgent.exe"],capture_output=True); time.sleep(3)
def start(): began=time.monotonic(); p=subprocess.Popen([str(exe)]); return p,began
def put_old(): subprocess.run([str(old),"/VERYSILENT","/NORESTART","/SUPPRESSMSGBOXES"],check=True); time.sleep(1); print("installed:",version())
def close():  # as with its own "Quit"
    pids=set(inner()); found=[]
    @ctypes.WINFUNCTYPE(wintypes.BOOL,wintypes.HWND,wintypes.LPARAM)
    def each(h,_):
        pid=wintypes.DWORD(); ctypes.windll.user32.GetWindowThreadProcessId(h,ctypes.byref(pid)); words=ctypes.create_unicode_buffer(200); ctypes.windll.user32.GetWindowTextW(h,words,200)
        if pid.value in pids and words.value=="Sky Agent": found.append(h)
        return True
    ctypes.windll.user32.EnumWindows(each,0)
    for h in found: ctypes.windll.user32.PostMessageW(h,0x10,0,0)
    return len(found)
faults=[]
def want(good,what): print("right" if good else "WRONG","|",what,flush=True); faults.append(what) if not good else None
settings=data/"settings.json"; data.mkdir(parents=True,exist_ok=True); settings.write_text(json.dumps({"chosen":True,"task_ai":"off","about_me":"Maple Leaf"}))
put_old(); want(version().startswith(OLD),"the old version is installed")
publish(Ed25519PrivateKey.generate()); start(); want(until(lambda: "/update.json" in asked,120),"it looks for a new version by itself"); time.sleep(6)
want("/setup.exe" not in asked and not state.exists(),"a note signed by somebody else: nothing is downloaded"); end()
publish(secret); start(); want(until(state.exists,150),"a note signed by us: downloaded in the background"); want(version().startswith(OLD) and bool(inner()),"meanwhile it goes on, and nothing is installed")
print("windows asked to close:",close()); want(until(lambda: not inner(),40),"it quits"); want(until(lambda: version().startswith(NEW),150),"quitting installs the new version")
time.sleep(8); want(not inner(),"and it stays closed"); start(); want(until(lambda: inner() and not state.exists(),60),"the new version starts and has tidied up"); end()
put_old(); want(version().startswith(OLD),"the old version again"); start(); want(until(state.exists,150),"downloaded again"); end()  # as if the PC was switched off
_,began=start(); want(until(lambda: version().startswith(NEW) and bool(inner()) and not state.exists(),180),f"the next start installs it and starts it again"); print(f"  that took {time.monotonic()-began:.0f} s")
time.sleep(5); want(len(inner())==1,"there is one copy"); want(json.loads(settings.read_text()).get("about_me")=="Maple Leaf","the settings are still there"); end()
log=data/"logs"/"crash.log"; print("notes:\n"+(log.read_text(errors="replace") if log.exists() else "none"))
if faults and (data/"updates"/"install.log").exists(): print((data/"updates"/"install.log").read_text(errors="replace")[-6000:])
print("faults:",faults or "none"); sys.exit(bool(faults))
