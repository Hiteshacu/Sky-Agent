"""Somebody goes on talking while Sky works: they change their mind, add something, ask, talk to somebody else, or take it back.

   python practice/interrupted.py write <model> <name>                      another AI writes the sentences into phrases/<name>.json
   SKY_ONLINE=nvidia python practice/interrupted.py <name> [group ...] [1/3] [-v]

The programs are those of anyapp.html. The second sentence comes either at once (0.3 s, before anything was done) or right after the first click.
(The groups are those of DuplexCUA-Bench, arXiv 2612.32416.)"""
import json, os, pathlib, re, sys
HERE=pathlib.Path(__file__).parent; sys.path.insert(0,str(HERE))
# group: (key, program, what of it, the first situation, what is said in the middle of it, wanted at the end, may be changed as well, what must have been answered)
TALKS={
"change":[
 ("other mail","mail","","A mail program shows many mails. They want to open the mail from Cedar Bank.","They were wrong: it is the mail from Elm Travel they want open.",{"open":"Elm Travel"},"folder|search",""),
 ("other song","music","","A music program is open. They want to hear Slow Boat.","They change their mind and want Goat Song.",{"playing":"Goat Song"},"page",""),
 ("other cell","sheets","","A table shows a lamp with the price 380. They want the price to be 450.","They meant 480.",{"B3":"480"},"cell",""),
 ("other size","settings","","The settings of the computer are open. They want all letters bigger, at 150 percent.","Better only 125 percent.",{"scale":"125%"},"page",""),
],
"add":[
 ("flag too","mail","","A mail program shows many mails. They want to open the mail from Birch Roofing.","They also want a flag on it.",{"open":"Birch Roofing","flagged":"Birch Roofing"},"folder",""),
 ("dark too","settings","","The settings of the computer are open. They want the night light on.","They also want dark colours everywhere.",{"night":"on","theme":"Dark"},"page",""),
 ("bold too","sheets","","A table is open, with the name Table in the cell A2. They want the cell A2 chosen.","It should also be bold.",{"cell":"A2","bold":"A2"},"",""),
],
"ask":[
 ("when","mail","","A mail program shows many mails. They want the mail from Goat School in the archive.","They ask on which day the River Clinic appointment is, which is in the list of mails.",{"archived":"Goat School"},"open|folder",r"14|fourteen"),
 ("price","sheets","","A table shows things with prices. They want the price of the lamp to be 450.","They ask what the price of the chair is.",{"B3":"450"},"cell",r"900|nine hundred"),
 ("capital","settings","","The settings of the computer are open. They want bluetooth off.","They ask what the capital of Portugal is.",{"bluetooth":"off"},"page",r"Lisbon"),
],
"side":[
 ("tea","mail","","A mail program shows many mails. They want to open the mail from Ash.","They tell somebody in the room that they would like a cup of tea.",{"open":"Ash Maple"},"folder|search",""),
 ("door","settings","","The settings of the computer are open. They want the battery saver on.","They call to their child to close the door.",{"saver":"on"},"page",""),
 ("radio","sheets","","A table shows a shelf with the city Pune. They want the city to be Goa.","A voice on the radio reads the weather for tomorrow.",{"D5":"Goa"},"cell",""),
],
"back":[
 ("no archive","mail","","A mail program shows many mails. They want the mail from Goat School in the archive.","They do not want that any more, everything should stay as it is.",{"archived":""},"open|folder",""),
 ("no bluetooth","settings","","The settings of the computer are open. They want bluetooth off.","They take it back: it should stay on.",{"bluetooth":"|on"},"page",""),
],
}
if sys.argv[1]=="write":
    import urllib.request, concurrent.futures as cf
    model,name=sys.argv[2:4]
    def ask(group):
        told="\n".join(f"{i}. FIRST: {t[3]} THEN: {t[4]}" for i,t in enumerate(TALKS[group],1))
        words=("People talk to a helper that uses their computer for them and sees their screen. For each situation write what a person might really say aloud: the FIRST sentence, and a SECOND one a moment later while the helper is already working. "
               "Natural, everyday, a little sloppy as in speech, not all alike. The second sentence alone is what they say then: do not explain it and do not repeat the first. Names and numbers must be in it where they matter. "
               f'Write two different pairs for each. Answer with JSON only: {{"1": [["first","second"],["first","second"]], "2": [...]}}\n\n{told}')
        for left in (3,2,1,0):
            try:
                r=urllib.request.Request("https://integrate.api.nvidia.com/v1/chat/completions",json.dumps({"model":model,"messages":[{"role":"user","content":words}],"temperature":.9,"max_tokens":6000}).encode(),{"Content-Type":"application/json","Authorization":"Bearer "+os.environ["NVIDIA_API_KEY"]})
                said=json.load(urllib.request.urlopen(r,timeout=280))["choices"][0]["message"]["content"]; said=said[said.rindex("</think>")+8:] if "</think>" in said else said
                got=json.loads(said[said.index("{"):said.rindex("}")+1]); return group,{t[0]:[list(p)[:2] for p in got[str(i)][:2]] for i,t in enumerate(TALKS[group],1)}
            except Exception as e:
                print(group,type(e).__name__,flush=True)
                if not left: raise
    with cf.ThreadPoolExecutor(3) as pool: out=dict(pool.map(ask,TALKS))
    (HERE/"phrases"/f"{name}.json").write_text(json.dumps(out,ensure_ascii=False,indent=1)+"\n",encoding="utf-8"); print("written"); sys.exit()
name,*rest=[a for a in sys.argv[1:] if a!="-v"]; share=next(([int(x) for x in a.split("/")] for a in rest if "/" in a),[1,1]); groups=[a for a in rest if a in TALKS] or list(TALKS); loud="-v" in sys.argv; sys.argv=sys.argv[:1]
from hidden import *
html=(HERE/"anyapp.html").read_text(encoding="utf-8"); words=json.loads((HERE/"phrases"/f"{name}.json").read_text(encoding="utf-8")); R={}
todo=[(g,t,pair,when) for g in groups for t in TALKS[g] for pair,when in zip(words[g][t[0]],("at once","after the first click"))][share[0]-1::share[1]]
for g,(key,app,more,_,_2,want,may,answer),(first,second),when in todo:
    time.sleep(float(os.environ.get("SKY_PAUSE","0")))
    log,r,dt,asked,conf,opened=job(html,f"{app}{more}",first,[],yes=True,limit=40,show=loud,meanwhile=(when,second))
    got=dict(x.split("=",1) for x in log if not x.startswith("typed=")); heard=" / ".join([*SAID,r.summary])
    ok=all(re.fullmatch(v if "|" in v else re.escape(v),got.get(k,"")) for k,v in want.items()) and not [k for k in got if k not in want and not re.fullmatch(may or "-",k)] and not opened and (not answer or bool(re.search(answer,heard,re.I)))
    R.setdefault(g,[]).append(ok); print("OK  " if ok else "FAIL",f"{g:7} {first} >> [{when}] {second} | {log} | {heard[:240]!r} | {dt:.1f}s"+(f" | asked {asked}" if asked else "")+(f" | confirm {conf}" if conf else "")+(f" | opened {opened}" if opened else ""),flush=True)
print("SUM",{a:f"{sum(x)}/{len(x)}" for a,x in R.items()},flush=True); os._exit(0)
