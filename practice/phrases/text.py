"""Working with text by voice: what does Sky understand, right after it wrote "Good morning everyone. I will come tomorrow."?
Nothing is clicked, no AI is asked.  python practice/phrases/text.py text.txt [-v]"""
import sys,pathlib
from unittest import mock
HERE=pathlib.Path(__file__).resolve().parent; sys.path.insert(0,str(HERE.parent.parent))
import tests  # noqa: F401  keeps the user's files, programs and memory out of it
from tests.test_offline import FakeHost
from skyagent import agent as am, editing
from skyagent.agent import RunResult
from skyagent.config import Settings
from skyagent.inputs import Control
def named(p):
    if p is None: return ""
    unit=p.unit+(str(p.n) if p.n else "")+(f"x{p.count}" if p.unit and p.count>1 else "")
    return ":"+(p.what if p.what!="unit" else "")+unit+(f"({p.words})" if p.words else "")+(f"[{named(p.start)[1:]}..{named(p.end)[1:]}]" if p.start or p.end else "")
def told(e): return e.do+named(e.part)+(f"={e.text}" if e.text else "")+(f" ^{e.spot}" if e.spot else "")+named(e.by)+(f" @{e.place}" if e.place else "")+(" new" if e.new else "")+(" every" if e.every else "")
def way(sentence):
    seen=[]; a=am.Agent(Settings(),FakeHost(True)); note=lambda w: lambda *x,**k: (seen.append(w),RunResult(w,True,[]))[1]
    def plan(p,*x): seen.append("+".join(s.kind for s in p.steps) or p.kind); return RunResult("",True,[])
    def own(kind,*x): seen.append(" | ".join(map(told,kind[1])) if kind[0]=="text" else kind[0]); return RunResult("",True,[])
    parts={"_run_instant":lambda c,*x: note("do:"+"+".join(i.action for i in c))(),"_run_plan":plan,"_make":note("make"),"_run_job":note("job"),"_run_guide":note("guide"),"_focus_target":lambda: None,"_go_own_way":own,
        "_text_now":lambda: editing.Now("Good morning everyone. I will come tomorrow.",True)}
    with mock.patch.multiple(a,**parts): r=a.run(sentence,Control())
    return (seen or ["said: "+r.summary[:90]])[0]
if __name__=="__main__":
    n=ok=0
    for f in [x for x in sys.argv[1:] if x.endswith(".txt")] or ["text.txt"]:
        for line in (HERE/f).read_text(encoding="utf-8").splitlines():
            if not line or line[0]=="#": continue
            want,sentence=line.rsplit(" <- ",1); got=way(sentence); good=got.startswith(want[1:]) if want[0]=="~" else got==want; n+=1; ok+=good
            if not good or "-v" in sys.argv: print("ok " if good else "BAD",f"{sentence}\n      got  {got}"+("" if good else f"\n      want {want}"))
    print(ok,"/",n); sys.exit(ok<n)
