"""One sentence after the other on one page, as in real use:   python practice/converse.py video   (without --ai: no AI is asked; with SKY_ONLINE=nvidia and --ai: the real one)

After each sentence the page tells what happened, and that is compared. A sentence that did the wrong thing does not stop the rest."""
import sys
AI="--ai" in sys.argv; ARGS=[a for a in sys.argv[1:] if not a.startswith("--")]
import hidden
from hidden import *
exec(open(S/"talks.py",encoding="utf-8").read())
if not AI: taskbrain.choose=lambda s: None
asked=[0]; _d=taskbrain.TaskBrain.decide
def decide(self,*a,**k): asked[0]+=1; return _d(self,*a,**k)
taskbrain.TaskBrain.decide=decide
_wins=[]; winapi.show_window=lambda h,how: _wins.append(how)
if not hasattr(winapi.user32,"IsIconic") or os.name!="nt": winapi.user32.IsIconic=lambda h: 0; winapi.user32.IsWindow=lambda h: 1
A._windows=lambda s: winapi.app_windows()
from skyagent import sound
sound.players=lambda: None; sound.is_playing=lambda *a: False; sound.pause_all=lambda: None; sound.volume=lambda: 50; _vol=[]; sound.set_volume=lambda n: _vol.append(n) or n; sound.mute=lambda on=None: on
run=A.run; TALK=[]; R=[]; running=[]
def ran(self,said,*a,**k):
    if running: return run(self,said,*a,**k)  # it takes the same sentence up again in another way
    running.append(1)
    want=TALK.pop(0); before=len(hidden.PAGE.state.get("log",[])); n=asked[0]; w=len(_wins); s=time.time()
    try: r=run(self,said,*a,**k)
    except Exception as e: r=am.RunResult(f"{type(e).__name__}: {e}",False)
    running.clear(); time.sleep(.25); new=hidden.PAGE.state.get("log",[])[before:]+["window "+x for x in _wins[w:]]
    try: ok=bool(want(new,r))
    except Exception as e: ok=False; new.append(f"check: {e}")
    R.append(ok); print("OK  " if ok else "FAIL",f"{said[:60]:60} | {new} | {r.summary[:150]!r} | {time.time()-s:.1f}s, {asked[0]-n} questions",flush=True)
    return am.RunResult("",True)
A.run=ran; A._named_site='barnmarket.example'  # as if that shop had been opened by its name
for name in ARGS:
    file,q,lines=TALKS[name]; TALK[:]=[c for _,c in lines]
    print("==",name,flush=True)
    log,r,dt,a,conf,opened=job((S/file).read_text(encoding="utf-8"),q,[w for w,_ in lines],[],yes=False,limit=float(os.environ.get("SKY_LIMIT","600")),show="--show" in sys.argv)
    if opened: print("     would have opened:",opened)
print(f"{sum(R)}/{len(R)}, {asked[0]} questions to the AI"); os._exit(0 if all(R) else 1)
