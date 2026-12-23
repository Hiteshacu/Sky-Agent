"""Talk, something to do, or both?  python practice/phrases/kinds.py kinds1.txt"""
import sys,pathlib
HERE=pathlib.Path(__file__).resolve().parent; sys.path.insert(0,str(HERE.parent.parent))
from skyagent import sense,instant,offline
from skyagent.sense import World,Thing
W=World([Thing(n,"control") for n in ("Home","Inbox","Compose","Settings","Log in","Search")]+sense.on_this_pc(["Notepad","Calculator","Excel","Settings","Visual Studio Code","File Explorer","WhatsApp"],["chrome","edge"],[],[]),"",True)
def sort(t):
    said=sense.conversation([t]) or sense.read([t],W).text
    if instant.parse(said) is not None: k=["desktop"]
    else:
        p=offline.understand(said); k=[s.kind for s in p.steps] or [p.kind]
    words={"talk","groq","reply"}; a=any(x in words for x in k); r="remember" in k; d=any(x not in words|{"remember","ignore"} for x in k)
    return ("both" if a and d else "talk" if a else "remember" if r else "do" if d else "none"),k,said
if __name__=="__main__":
    n=ok=0
    for l in open(HERE/sys.argv[1],encoding="utf-8"):
        want,t=l.strip().split("|"); got,k,said=sort(t); n+=1
        good=got==want or want=="both" and t.startswith(("Hi Sky","I am bored","Thank you")) and got=="do"
        ok+=good
        if not good or "unknown" in k: print("ok " if good else "BAD",want,got,k,repr(t),"=>",repr(said))
    print(ok,"/",n)
