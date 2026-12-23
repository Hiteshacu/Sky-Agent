"""Are spoken-style sentences understood?  python practice/phrases/commands.py setA.txt"""
import sys,re,pathlib
HERE=pathlib.Path(__file__).resolve().parent; sys.path.insert(0,str(HERE.parent.parent))
from skyagent import sense,instant,offline
from skyagent.sense import World,Thing
from skyagent.instant import Command
def world(focus="text",browser=True):
    t=[Thing(n,"control") for n in ("Compose","Inbox","Starred","Sent Items","Drafts","Settings","Log in","Send","Help")]
    t+=[Thing(n,"field",a) for n,a in (("To recipients",("To",)),("Subject",()),("Search mail",()),("Message Body",("Body","message")))]
    t+=[Thing(n,"tab") for n in ("Inbox - Maple mail","Train times")]
    t+=[Thing(n,"window") for n in ("chrome","google chrome","Google Chrome","Inbox","code","Visual Studio Code","main.py","notepad","Notepad","Untitled")]
    return World(t+sense.on_this_pc(["Notepad","Calculator","Excel","Settings","Visual Studio Code","File Explorer","WhatsApp","Google Chrome"],["chrome","edge"],[],[]),focus,browser,front=("chrome","google chrome","Google Chrome","Inbox"))
W=world()
def judge(want,t):
    said=sense.conversation([t]); r=sense.read([t],W) if not said else None
    text=said or r.text; c=instant.parse(text); score=r.score if r else 1
    if c is None:
        k=[s.kind for s in offline.understand(text).steps]; got="talk" if not k or set(k)<= {"talk","groq","remember"} else "/".join(k)
    else: got="+".join(x.action for x in c)
    low=text.lower().strip()
    if want=="TALK": ok=c is None and got in("talk","unknown","lookup")
    elif want=="NOTCLOSE": ok="close_app" not in got
    else: ok=c is not None and (bool(re.match(want,low)) or want.startswith("scroll") and "scroll" in got or want=="search" and "web_search" in got or want=="refresh" and c[0].args.get("keys")=="f5" or want=="switch to" and low.startswith("open"))
    return ok,got,text,score,(r.choices if r else ())
if __name__=="__main__":
    n=g=0
    for l in open(HERE/sys.argv[1],encoding="utf-8"):
        want,_,t=l.strip().rpartition("|"); ok,got,text,score,ch=judge(want,t); n+=1; g+=ok
        if not ok or "-v" in sys.argv: print("ok " if ok else "BAD",f"{score:.2f}",want,"|",t,"=>",got,repr(text),ch or "")
    print(g,"/",n)
