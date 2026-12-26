"""The hard sentences once more, with the answers a real AI gave to them: no key and no internet needed.   python practice/replay.py [player shop feed article] [part of a sentence] [1/3: only the first third of the walks, to run three at once]

phrases/answers.json holds every sentence of the sets other1 to other6 that once went wrong, with what the online AI answered to "which order is that, here?". So this shows whether
the program makes the right thing of these answers. It does not show what an AI would answer today, and "reading the page" is played by handing back its text: only the way there is tested."""
import json, pathlib, sys
from types import SimpleNamespace
HERE=pathlib.Path(__file__).parent; sys.path.insert(0,str(HERE)); given=[a for a in sys.argv[1:] if not a.startswith("--") and "/" not in a]; share=next(([int(x) for x in a.split("/")] for a in sys.argv if a[0].isdigit() and "/" in a),[1,1]); sys.argv=[sys.argv[0],"--ai",*[a for a in sys.argv if a=="--show"]]
KNOWN=json.loads((HERE/"phrases"/"answers.json").read_text(encoding="utf-8")); only=[t for t in given if t in KNOWN] or list(KNOWN); part=[a.lower() for a in given if a not in KNOWN]
exec((HERE/"converse.py").read_text(encoding="utf-8").split("for name in ARGS:")[0])
source=(HERE/"other_words.py").read_text(encoding="utf-8"); exec(source[source.index("def fair("):source.index("def again(")]); exec(source[source.index("LOOSER={"):source.index("lines=[")])
ANSWERS={s:a for t in KNOWN.values() for _,s,a in t}; NOW=[""]
class Recorded:
    title="recorded answers"; online=True; service="nvidia"; prefers=(); hedge=0.0; model="recorded"
    def decide(self,messages,form,stop,most=0,deep=False,**k):
        if "about_this_page" not in form["properties"]: raise RuntimeError("only the first question is recorded")
        said=messages[-1]["content"].rsplit("SENTENCE: ",1)[1].split("\n")[0]
        return dict(ANSWERS.get(said) or {"wish":said,"about_this_page":True,"orders":[],"that_is_all":True})
    def chat(self,tools,messages,**k): return SimpleNamespace(content=messages[-1]["content"].split("<page>")[-1].split("</page>")[0][:6000],tool_calls=[])
mind=Recorded(); taskbrain.choose=lambda s: mind; taskbrain.talker=lambda s: mind
TOTAL=[]; STRICT=[True]
def again(self,said,*a,**k):
    if running or not PLAN: return ran(self,said,*a,**k)
    plain,other,check=PLAN.pop(0)
    strict=check; STRICT[:]=[True]
    if other:
        check=fair(other,check)
        if plain in ("read the comments","read the reviews") and SHOWS.search(other): check=(lambda c: lambda l,r: c(l,r) or "here are the" in r.summary.lower())(check)
    loose=check; check=lambda l,r: (STRICT.__setitem__(0,bool(strict(l,r))),loose(l,r))[1]
    TALK[:]=[check]; n=len(R)
    if not other:
        import contextlib, io
        with contextlib.redirect_stdout(io.StringIO()): ran(self,plain,*a,**k)
        return am.RunResult("",True)
    ran(self,other,*a,**k); TOTAL.append(R[n])
    if R[n] and not STRICT[0]:  # right, but the next sentence needs the page as the plain order leaves it
        TALK[:]=[lambda l,r: True]
        import contextlib, io
        with contextlib.redirect_stdout(io.StringIO()): ran(self,plain,*a,**k)
    if not R[n]:
        print("     wanted:",plain,"| the AI:",json.dumps(ANSWERS[other],ensure_ascii=False)[:330]); TALK[:]=[lambda l,r: True]
        import contextlib, io
        with contextlib.redirect_stdout(io.StringIO()): ran(self,plain,*a,**k)
    return am.RunResult("",True)
A.run=again
for talk in only:
    walk=0; file,q,lines=TALKS[talk]; lines=[(w,LOOSER.get(w,c)) for w,c in lines]; left={}
    for plain,s,_ in KNOWN[talk]:
        if not part or any(p in s.lower() for p in part): left.setdefault(plain,[]).append(s)
    while any(left.values()):  # one walk through the talk after the other, until each sentence was said at its place
        PLAN=[]
        for w,c in lines: PLAN.append((w,left[w].pop(0) if left.get(w) else None,c))
        while PLAN and not PLAN[-1][1]: PLAN.pop()
        walk+=1
        if PLAN and walk%share[1]!=share[0]%share[1]: continue
        if not PLAN: print("no place in the talk for",{k:v for k,v in left.items() if v}); break
        job((S/file).read_text(encoding="utf-8"),q,[w for w,_,_ in PLAN],[],yes=False,limit=900,show="--show" in sys.argv)
print(f"{sum(TOTAL)}/{len(TOTAL)}"); os._exit(0 if all(TOTAL) else 1)
