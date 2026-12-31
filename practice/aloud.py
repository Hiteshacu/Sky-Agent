"""The whole way, at real speed: a made-up voice says a sentence as people talk (with "uh", corrections and pauses to think), Sky's own
listening hears it block by block as from a microphone, understands it with the window in front, and does it in a program that Sky was
never made for (the wishes and pages of anyapp.py).

    python practice/aloud.py say <name> [1/3]                      make the recordings of phrases/<name>.json first (slow, once)
    SKY_ONLINE=nvidia python practice/aloud.py <name> [mail …] [1/3] [--room] [--ears] [--typed] [-v]

after: seconds from the last word to the first action; below zero: it began while the person still spoke. --ears: the sound also goes to the online AI (hearsound.py). --typed: the same sentences without
the voice, to see what is lost by listening. Needs the same as listen.py (SKY_VOICES, SKY_SPEECH) and as hidden.py."""
import functools, json, os, pathlib, queue, re, sys, threading, time
from array import array
from types import SimpleNamespace
HERE=pathlib.Path(__file__).parent; sys.path.insert(0,str(HERE))
import numpy as np
import listen
PAUSES=(0.9,1.3,0.7,1.1,1.6)  # seconds: people stop to think for 0.5 to 2
def trimmed(w):
    loud=np.flatnonzero(np.abs(w)>.02*np.abs(w).max()); return w[loud[0]:loud[-1]+1]
def recording(text,i):
    """The sentence in one of eight voices, with a silence where the dots are."""
    text=re.sub(r"[\"“”()*]|(?<!\w)['‘’]|['‘’](?!\w)","",re.sub(r"\s*[—–]+\s*",", ",text.replace("&"," and "))); sid=list(listen.VOICES.values())[i%8]; parts=[p.strip(" ,") for p in re.split(r"\s*(?:\.\.\.|…)\s*",text) if re.search(r"\w",p)]; out=[]
    for k,p in enumerate(parts): out+=[trimmed(listen.said(p,sid))]+([np.zeros(int(PAUSES[(i+k)%5]*16000),dtype=np.float32)] if k<len(parts)-1 else [])
    return np.concatenate(out)
name,*rest=[a for a in sys.argv[1:] if a[0]!="-"]; make=name=="say"
if make: name,*rest=rest
words=json.loads((HERE/"phrases"/f"{name}.json").read_text(encoding="utf-8"))
share=next(([int(x) for x in a.split("/")] for a in rest if "/" in a),[1,1]); every=[(app,key,said) for app,d in words.items() for key,two in d.items() for said in two]
todo=[(i,*w) for i,w in enumerate(every) if (not (apps_:=[a for a in rest if a in words]) or w[0] in apps_) and (not (keys:=[a for a in rest if "/" not in a and a not in words]) or w[1] in keys)][share[0]-1::share[1]]
if make:
    unknown=set()
    for i,_,_,said in todo:
        try: recording(said,i)
        except SystemExit as e: unknown.add(str(e))
    print(len(todo),"recordings",*unknown,sep="\n",flush=True); os._exit(0)
sys.argv=[sys.argv[0],name]
from anyapp import WISHES,right
import hidden
from hidden import A,Control,FIRST,job
from skyagent import ears,followups,hearsound,spelling,ui,voice
from skyagent.config import Settings
typed,loud,far="--typed" in os.environ.get("SKY_ARGS","")+" ".join(sys.orig_argv),"-v" in sys.orig_argv,"--room" in sys.orig_argv; online="--ears" in sys.orig_argv
if not typed:
    ears.folder=lambda model: pathlib.Path(os.environ["SKY_SPEECH"])/ears.MODELS[model][0]; ears.memory_gb=lambda: float(os.environ.get("SKY_MEMORY","16"))
    hearing=ears.Ears(); hearing.better=ears.memory_gb()>11
    if not hearing.load(): sys.exit(hearing.problem)
    end=time.time()+60
    while hearing.better and not hearing.judges and time.time()<end: time.sleep(.1)
    listen._all_words("ok"); spelling.available,spelling.known=lambda: True,lambda w: w.lower() in listen._KNOWN
HEARD=[]; SPOKE=[0.0]  # what came out of the listening; when the last word was over
def talk(wave):
    """Somebody speaks at the speed of life, and the parts of ui.App that listen and hand on do their work (ui needs a real window: this stands for it)."""
    def go(agent,first):
        agent.settings.online_ears="on" if online else "off"
        jobs,results=queue.Queue(),[]; state=SimpleNamespace(control=None,task="",over=False)
        app=SimpleNamespace(listening=None,agent=agent,ears=hearing,settings=agent.settings,hearsound=hearsound.Sound(),unclear=0,behind=False,pending=None,busy=False,open_jobs=[],ui_queue=queue.Queue(),doubtful=False,_local_speech=lambda: True,era=0,heard_at=("",0.0),utterances=queue.Queue(),ready=lambda: None)
        for n in ("_still_quiet","_special","_understood","_early","_take_early","_stop_said","_new_words","_take_in","_heard","_with_the_sound","_weighed"):
            if hasattr(ui.App,n): setattr(app,n,functools.partial(getattr(ui.App,n),app))
        def submit(said,spoken=True):
            HEARD.append(f"{said} [{time.time()-SPOKE[0]:+.1f}]"); running=state.control
            if running and not running.stopped and agent.live_now and not agent._sure_order(said): return running.tell(said)
            if running and not running.stopped and not followups.looks_like_one(said) and not ui._ADDS.match(said) and not agent._changes: running.replace()
            jobs.put(said)
        app.submit=submit; app._take_in=lambda text: app._heard(text,0); running_jobs=threading.Event()
        def ear():
            chance=np.random.default_rng(1); whole=np.concatenate([np.zeros(8000),wave,np.zeros(48000)]).astype(np.float32)+0
            whole+=chance.standard_normal(len(whole)).astype(np.float32)*.0015; samples=array("h",(np.clip(whole,-1,1)*32000).astype(np.int16).tobytes()); cutter=voice.Segmenter(ears.speech_detector()); began=time.time(); SPOKE[0]=began+(8000+len(wave))/16000
            for at in range(0,len(samples)-voice.BLOCK,voice.BLOCK):
                time.sleep(max(0,began+(at+voice.BLOCK)/16000-time.time())); was=cutter.heard; got=cutter.feed(samples[at:at+voice.BLOCK])
                if got is None and cutter.check_now and (so_far:=cutter.so_far()):
                    t0=time.time(); quiet=app._early(so_far,cutter.quiet_seconds)
                    if loud: print(f"   look at {t0-SPOKE[0]:+.1f}, quiet {cutter.quiet_seconds:.2f}, took {time.time()-t0:.2f} -> {quiet}")
                    if quiet<=0: cutter.finish(); continue
                    cutter.end_silence=quiet
                if cutter.heard and not was: agent.hears_now(); agent.look_quietly() if not app.busy else None
                if got is not None and loud and app.hearsound._asked: threading.Thread(target=lambda f=app.hearsound._asked[2],t=time.time(): print(f"   the online ear, {time.time()-SPOKE[0]:+.1f}: {f.exception(5) or f.result()!r} after {time.time()-t:.1f} more"),daemon=True).start()
                if got is not None: app._heard(app._understood(voice.to_wav(got),agent),0)
                while not app.ui_queue.empty(): app.ui_queue.get_nowait()
            state.over=True
        threading.Thread(target=ear,daemon=True).start(); end=time.time()+len(wave)/16000+45
        while time.time()<end:
            try: said=jobs.get(timeout=.05)
            except queue.Empty:
                if state.over: break
                continue
            c=state.control=Control(); app.busy=True; app.open_jobs=[1]
            try: results.append(agent.run(said,c,mode="drive",spoken=True))
            except Exception as e: results.append(SimpleNamespace(success=False,summary=f"{type(e).__name__}: {e}"))  # it was stopped, for something that was said later
            for later in c.take_messages(): jobs.put(later)
            state.control=None; app.busy=False; app.open_jobs=[]
        return results[-1] if results else SimpleNamespace(success=False,summary="(heard nothing)")
    return go
if __name__=="__main__":
    html=(HERE/"anyapp.html").read_text(encoding="utf-8"); R={}; F=[]
    for i,app,key,said in todo:
        more,_,want,may=next(w[1:] for w in WISHES[app] if w[0]==key); time.sleep(float(os.environ.get("SKY_PAUSE","0"))); HEARD.clear()
        if not typed:
            wave=recording(said,i); wave=wave/np.abs(wave).max()*.5
            if far: wave=listen.room(wave,i); wave=wave/np.abs(wave).max()*.35
        log,r,dt,asked,conf,opened=job(html,f"{app}{more}",said if typed else talk(wave),[],yes=True,limit=60,show=loud); ok=right(log,want,may) and not opened; R.setdefault(app,[]).append(ok)
        after=FIRST[0]-(0 if typed else SPOKE[0]-hidden.BEGAN[0]) if FIRST else None; F+=[after] if after is not None else []
        print("OK  " if ok else "FAIL",f"{app:8} {said} | heard {HEARD} | {log} | {r.summary[:140]!r}"+(f" | after {after:.1f}" if after is not None else "")+(f" | asked {asked}" if asked else "")+(f" | opened {opened}" if opened else ""),flush=True)
    F.sort(); print("SUM",json.dumps({a:[sum(x),len(x)] for a,x in R.items()}),f"{sum(map(sum,R.values()))}/{sum(map(len,R.values()))}",f"first action after the last word: middle {F[len(F)//2]:.1f}s, 9 of 10 under {F[int(len(F)*.9)]:.1f}s" if F else "",flush=True); os._exit(0)
