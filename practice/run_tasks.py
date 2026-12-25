"""Longer tasks on practice pages, without the mouse:  python practice/run_tasks.py cinema shop   (needs Edge and the task AI)"""
from hidden import *
exec(open(S/"tasks.py",encoding="utf-8").read())
html=(S/"sites.html").read_text(encoding="utf-8"); R=[]
for name in sys.argv[1:]:
    page,t,answers,check=T[name]
    log,r,dt,asked,conf,opened=job(html,page,t,answers,yes=name in YES); ok=bool(check(log,r)) and not opened and r.summary!="Stopped."; R.append(ok)  # "Stopped.": the time was over
    print("OK  " if ok else "FAIL",name,"|",r.summary[:300].replace("\n"," / "),"|",log,f"| {dt:.0f}s | {len(r.steps)} steps",flush=True)
print(f"{sum(R)}/{len(R)}"); os._exit(0)
