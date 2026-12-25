"""Does the work go on for hours?   SKY_ONLINE=nvidia python practice/long_run.py 60 bus table form   (minutes, then tasks of tasks.py, again and again)

One process works on one task after the other with the real AI, while the connection is disturbed on purpose, again and again: the first model is
full, all are full, the internet is gone, the first model is slow, answers are nonsense. Every fourth task is cut off in the middle, and a new
agent has to go on with it after "continue". --calm: nothing is disturbed. At the end: how many were right, how many were interrupted, who answered, and whether the
program grew. Nothing is sent but the made-up pages."""
import collections, os, sys
CALM="--calm" in sys.argv; ARGS=[a for a in sys.argv[1:] if a!="--calm"]
import hidden
from hidden import *
exec(open(S/"tasks.py",encoding="utf-8").read())
from skyagent import relay
from skyagent.agent import RunResult
html=(S/"sites.html").read_text(encoding="utf-8"); MINUTES=float(ARGS[0]); NAMES=ARGS[1:]
ROUND=[("nothing",45),("first model full",40),("nothing",20),("all models full",25),("nothing",30),("no internet",25),("nothing",30),("first model slow",40),("nothing",20),("nonsense",25)]
BEGAN=time.time(); real=taskbrain.TaskBrain._post; count=collections.Counter(); who=collections.Counter(); lost=[0.0]
def trouble():
    if CALM: return "nothing"
    at=(time.time()-BEGAN)%sum(s for _,s in ROUND)
    for what,s in ROUND:
        if at<s: return what
        at-=s
def post(self,body,stop,patience):
    what=trouble() if body else "nothing"; first=bool(body) and body["model"]==self.model
    if what=="all models full" or what=="first model full" and first: count["made: "+what]+=1; return 429,"Too Many Requests",0.0
    if what=="no internet": count["made: "+what]+=1; return 0,"URLError",0.0
    if what=="nonsense" and first: count["made: "+what]+=1; return 200,{"choices":[{"message":{"content":"Sure, I will do that!"}}]},0.0
    if what=="first model slow" and first:
        count["made: "+what]+=1; ends=time.time()+20
        while time.time()<ends and not stop(): time.sleep(.05)
    got=real(self,body,stop,patience)
    if body: count[f"real answer {got[0] or got[1]}"]+=1
    return got
taskbrain.TaskBrain._post=post
class Fall(BaseException): "the program ends in the middle"
cut=[0]; decide=taskbrain.TaskBrain.decide
def decided(self,*a,**k):
    if cut[0]:
        cut[0]-=1
        if not cut[0]: raise Fall
    before=self.lost; r=decide(self,*a,**k); who[self.last.split("/")[-1]]+=1; lost[0]+=self.lost-before; return r
taskbrain.TaskBrain.decide=decided
run=A.run; before_it=[None]
def ran(self,task,*a,**k):
    if task=="continue" and before_it[0]: return before_it[0]  # it was done before it could be cut off
    before_it[0]=None
    try: before_it[0]=r=run(self,task,*a,**k); return r
    except Fall:  # as a program that was started again: only what lies on the disk is left
        count["cut off"]+=1; self.unfinished=hidden._kept(hidden.LEFT,lambda: True); self.graph=graph.Graph(None); return RunResult("cut off on purpose",False)
A.run=ran
def size(): return int(next(l.split()[1] for l in open("/proc/self/status") if l.startswith("VmRSS")))//1024 if os.path.exists("/proc/self/status") else 0
right=done=broke=first=n=0
while time.time()-BEGAN<MINUTES*60:
    name=NAMES[n%len(NAMES)]; n+=1; page,t,answers,check=T[name]
    breaks=n%4==0 and isinstance(t,str); cut[0]=4 if breaks else 0; before=lost[0]
    log,r,dt,asked,conf,opened=job(html,page,[t,"continue"] if breaks else t,answers,yes=name in YES,limit=900,show=False)
    ok=bool(check(log,r)) and not opened and not re.match(r"Stopped\.$|Not done yet",r.summary); cut[0]=0
    stopped=bool(re.search(r"does not answer|Could not reach|cannot reach|I stopped after|usable answer",r.summary)); done+=1; right+=ok; broke+=stopped; first=first or size()
    print("OK  " if ok else "FAIL",name,"| cut off, then “continue”" if breaks else "",f"| {dt:.0f}s, {lost[0]-before:.0f}s of it waited | {'INTERRUPTED' if stopped else ''} | {r.summary[:200]!r}" + ("" if ok else f" | {log} | tried to open {opened}"),flush=True)
print(f"{right}/{done} right, {broke} interrupted, {count["cut off"]} cut off on purpose | {(time.time()-BEGAN)/60:.0f} minutes, {lost[0]:.0f}s waited | memory {first} -> {size()} MB, {threading.active_count()} threads"); print("answered by",dict(who)); print(dict(count)); os._exit(0)
