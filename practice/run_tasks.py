"""Longer tasks on practice pages, without the mouse:  python practice/run_tasks.py cinema shop   (needs Edge and the task AI; SKY_LIMIT: seconds for each, 110 if not set)"""
from hidden import *
exec(open(S/"tasks.py",encoding="utf-8").read())
html=(S/"sites.html").read_text(encoding="utf-8"); R=[]
for name in sys.argv[1:]:
    page,t,answers,check=T[name]
    log,r,dt,asked,conf,opened=job(html,page,t,answers,yes=name in YES,limit=int(os.environ.get("SKY_LIMIT","110"))); ok=bool(check(log,r)) and not opened and not re.match(r"Stopped\.$|Not done yet",r.summary); R.append(ok)  # "Stopped.": the time was over; "Not done yet" about work that is done is wrong too
    print("OK  " if ok else "FAIL",name,"|",r.summary[:300].replace("\n"," / "),"|",log,f"| {dt:.0f}s | {len(r.steps)} steps | Sky says {'done' if r.success else 'NOT done'}",flush=True)
print(f"{sum(R)}/{len(R)}"); os._exit(0)
