"""Which way does Sky take for the things that people have Skydive do? Nothing is clicked, no AI is asked.  python practice/phrases/skydive.py [-v] [skydive2.txt] [area]"""
import sys,pathlib,re
from unittest import mock
HERE=pathlib.Path(__file__).resolve().parent; sys.path.insert(0,str(HERE.parent.parent))
import tests  # noqa: F401  keeps the user's files, programs and memory out of it
from tests.test_offline import FakeHost
from skyagent import agent as am, instant, talk, taskbrain
from skyagent.agent import RunResult
from skyagent.config import Settings
from skyagent.inputs import Control
WAYS={"research":"research","read":"write","write":"write","put":"write","talk":"talk","groq":"talk","lookup":"do","desktop":"do","guide":"guide","unknown":"unknown","remember":"talk"}
def way(sentence):
    seen=[]; a=am.Agent(Settings(),FakeHost(True)); note=lambda w: lambda *x,**k: (seen.append(w),RunResult(w,True,[]))[1]
    def instant_(commands,*x): seen.append("do:"+"+".join(c.action for c in commands)); return RunResult("do",True,[])
    def plan(p,*x): seen.append("+".join(WAYS.get(s.kind,s.kind) for s in p.steps) or p.kind); return RunResult("",True,[])
    parts={"_run_instant":instant_,"_run_plan":plan,"_make":note("make"),"_run_job":note("job"),"_run_guide":note("guide"),"_focus_target":lambda: None}
    parts["_go_own_way"]=lambda own,*x: note({"later":"watch","paper":"table","mark":"guide","where":"guide","teach":"guide","start":"do"}.get(own[0],own[0]))()
    with mock.patch.multiple(a,**parts), mock.patch.object(taskbrain,"choose",return_value=mock.Mock()):
        r=a.run(sentence,Control())
    if seen==["unknown"] and len(sentence.split())>=4 and not talk.is_talk(sentence): seen=["job"]  # Agent._in_other_words: what no rule knows is tried step by step
    return (seen or ["said: "+r.summary[:90]])[0]
if __name__=="__main__":
    names=[x for x in sys.argv[1:] if x.endswith(".txt")] or ["skydive.txt"]; only=[x for x in sys.argv[1:] if x[0]!="-" and x not in names]; n=ok=0
    for line in [l for f in names for l in (HERE/f).read_text(encoding="utf-8").splitlines()]:
        if not line or line[0]=="#": continue
        area,want,sentence=line.split("|",2)
        if only and area not in only: continue
        got=way(sentence); good=re.split(r"[:+]",got)[0] in want.split(","); n+=1; ok+=good
        if not good or "-v" in sys.argv: print("ok " if good else "BAD",f"{area:10} {want:8} got {got[:70]:70} | {sentence}")
    print(ok,"/",n)
