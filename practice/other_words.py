"""The wishes of wishes.py in the words of somebody else, one after the other on the pages of converse.py.

   SKY_ONLINE=nvidia python practice/other_words.py write <model> <name>    another AI writes the sentences into phrases/<name>.json
   SKY_ONLINE=nvidia python practice/other_words.py <name> player 0 --ai    the sentences are said (0 or 1: the first or the second way of each)

A sentence that went wrong is counted, and then the plain order is given, not counted: so the next one begins where it should."""
import faulthandler, json, os, pathlib, sys
other_pause=float(os.environ.get("SKY_PAUSE","0"))  # a free key has its limit a minute
HERE=pathlib.Path(__file__).parent; sys.path.insert(0,str(HERE))
if sys.argv[1]=="write":
    import urllib.request
    from wishes import WISHES
    import concurrent.futures as cf
    model,name=sys.argv[2:4]
    def ask(talk,some):
        told="\n".join(f"{i}. {WISHES[talk][k]}" for i,k in enumerate(some,1))
        words=("People talk to a helper on their computer that can use web pages for them. For each situation write TWO sentences that a person might really say aloud then, each on its own: natural, "
               "everyday, not all alike, some short, some roundabout, some a little sloppy as in speech. Do not copy the words of the situation where there are others. Every sentence must make clear what is wanted, and names and numbers must be in it. "
               f'Answer with JSON only: {{"1": ["...", "..."], "2": [...]}}\n\n{told}')
        body={"model":model,"messages":[{"role":"user","content":words}],"temperature":.9,"max_tokens":6000}
        for left in (4,3,2,1,0):
            try:
                r=urllib.request.Request("https://integrate.api.nvidia.com/v1/chat/completions",json.dumps(body).encode(),{"Content-Type":"application/json","Authorization":"Bearer "+os.environ["NVIDIA_API_KEY"]})
                said=json.load(urllib.request.urlopen(r,timeout=100))["choices"][0]["message"]["content"]; said=said[said.rindex("</think>")+8:] if "</think>" in said else said
                got=json.loads(said[said.index("{"):said.rindex("}")+1]); return talk,{k:(got[str(i)][0],got[str(i)][1]) for i,k in enumerate(some,1)}
            except Exception as e:
                print(talk,type(e).__name__,flush=True)
                if not left: raise
    out={t:{} for t in WISHES}
    with cf.ThreadPoolExecutor(3) as pool:
        for talk,got in pool.map(lambda x: ask(*x),[(t,list(w)[i:i+4]) for t,w in WISHES.items() for i in range(0,len(w),4)]): out[talk].update(got)
    print({t:len(w) for t,w in out.items()})
    (HERE/"phrases"/f"{name}.json").write_text(json.dumps(out,ensure_ascii=False,indent=1),encoding="utf-8"); sys.exit()
name,talk,way=sys.argv[1],sys.argv[2],int(sys.argv[3]); sys.argv=[sys.argv[0],*sys.argv[4:]]
exec((HERE/"converse.py").read_text(encoding="utf-8").split("for name in ARGS:")[0])
file,q,lines=TALKS[talk]; words=json.loads((HERE/"phrases"/f"{name}.json").read_text(encoding="utf-8"))[talk]; C=[]; STRICT=[True]
_say=taskbrain.TaskBrain.decide; HEARD=[]
def decide(self,m,form,*a,**k):
    r=_say(self,m,form,*a,**k); HEARD.append({k:v for k,v in r.items() if v}) if "about_this_page" in form["properties"] else None; return r
taskbrain.TaskBrain.decide=decide
def fair(said,check):  # the author made up a title that is nowhere on the page: then "the page does not say that" is right as well
    made=[t for t in re.findall(r"['‘“\"]([A-Z][^'’”\"]{6,})['’”\"]",said) if t.lower() not in (S/file).read_text(encoding="utf-8").lower()] or talk=="article" and not re.search("bridge|this|it|here|article",said)
    if re.search(r"\b(?:final|very last) (?:10|ten) seconds of (?:the|this)",said,re.I): return lambda l,r: check(l,r) or "at 495" in l  # the end of the clip is what these words say
    if re.match(r"\W*which\b[^,.;]*\?$",said,re.I): return lambda l,r: check(l,r) or not l and re.search(r"It is .+₹|₹720",r.summary)  # a question: who tells it has done what was asked
    return (lambda l,r: check(l,r) or not l and re.search(r"does(?: not|n.t)|not (?:say|about|on)",r.summary)) if made else check
def again(self,said,*a,**k):  # one line of the talk: in the other words, and if that went wrong, plainly
    if running or not PLAN: return ran(self,said,*a,**k)
    if other_pause: time.sleep(other_pause)
    plain,other,check=PLAN.pop(0); strict=check; STRICT[:]=[True]; check=fair(other,check) if other else check
    if other and plain in ("read the comments","read the reviews") and SHOWS.search(other): check=(lambda c: lambda l,r: c(l,r) or "here are the" in r.summary.lower())(check)
    HEARD.clear()
    faulthandler.dump_traceback_later(60)  # one that hangs shows where
    loose=check; check=lambda l,r: (STRICT.__setitem__(0,bool(strict(l,r))),loose(l,r))[1]
    TALK[:]=[check]; n=len(R); ran(self,other or plain,*a,**k); ok=R[n]
    if other: C.append(ok)
    if not ok and other: print("     the AI:",HEARD)
    if (not ok or not STRICT[0]) and other:  # wrong, or right and yet not where the next sentence begins
        print("     then plainly:",end=" "); TALK[:]=[lambda l,r: True]; ran(self,plain,*a,**k)
    return am.RunResult("",True)
LOOSER={"search chess":has("^search .*chess"),"search for lemon rice on YouTube":has("^search .*lemon rice"),"search for lamps":has("^search .*lamp"),  # "chess lessons" is as good
 "copy the link of this page":lambda l,r: r.success and ("copied" in r.summary.lower() or "leafbook.example" in r.summary.lower())}
LOOSER["make the quantity 3"]=lambda l,r: "quantity 3" in l or any(x.startswith("cart ") and " x3 " in x for x in l)  # "add three lamps to my cart" does both
SHOWS=re.compile(r"\b(?:show|see|take me|scroll|go)\b",re.IGNORECASE)  # "show me the comments": to be there is what was asked for
lines=[(w,LOOSER.get(w,c)) for w,c in lines]
PLAN=[(w,words.get(w,[None,None])[way] if w in words and w not in [x for x,_ in lines[:i]] else None,c) for i,(w,c) in enumerate(lines)]
A.run=again; print("==",talk,way,flush=True)
job((S/file).read_text(encoding="utf-8"),q,[w for w,_ in lines],[],yes=False,limit=600,show="--show" in sys.argv)
print(f"{sum(C)}/{len(C)}, {asked[0]} questions to the AI"); os._exit(0)
