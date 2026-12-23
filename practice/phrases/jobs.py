"""Is it a job of several steps, one clear command, or talk? "prepared" has a way of its own, such as choices.py.  python practice/phrases/jobs.py jobs.txt"""
import sys,pathlib
HERE=pathlib.Path(__file__).resolve().parent; sys.path.insert(0,str(HERE.parent.parent))
from skyagent import instant,jobs
if __name__=="__main__":
    n=ok=0
    for l in open(HERE/sys.argv[1],encoding="utf-8"):
        want,t=l.strip().split("|"); got=jobs.is_job(t); n+=1; good=got==(want=="job"); ok+=good
        if not good or "-v" in sys.argv: print("ok " if good else "BAD",want,"|",t,"=>",got,[c.action for c in instant.parse(t) or ()] or None)
    print(ok,"/",n); sys.exit(ok<n)
