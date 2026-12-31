"""Programs that Sky was never made for, and sentences that another AI wrote: how much of what a person says there is understood and done?

   python practice/anyapp.py write <model> <name>              another AI says the wishes below in its own words, two ways each: phrases/<name>.json (a name with "aloud": as people talk, with pauses and corrections)
   SKY_ONLINE=nvidia python practice/anyapp.py <name> [mail …] [1/3] [-v]    every sentence on a fresh screen; right only if just that has changed

Look at the sentences of a new set only after its first number is written down: a rule for one of them would make the number worthless.
Of the programs, calendar, meeting, stock and paint are the ones to be kept unseen while something is built (HANDOVER.md)."""
import json, os, pathlib, re, sys, time
HERE=pathlib.Path(__file__).parent; sys.path.insert(0,str(HERE))
KEPT=("calendar","meeting","stock","paint")
# program: (key, more of the address, what the person wants, told neutrally, what must have changed in the end, what else may change)
WISHES={
"mail":[
 ("read","","You see the list of your mails. You want to read the one from Cedar Bank.",{"open":"Cedar Bank"},""),
 ("flag","","You see your mails. The one with the offer for the roof repair is important to you and shall get a flag.",{"flagged":"Birch Roofing"},"open"),
 ("archive","","You see your mails. You want the newsletter of the Goat School out of the inbox, in the archive, not deleted.",{"archived":"Goat School"},"open|folder"),
 ("drafts","","You are in the mail program. You want to see the mails that you began and never sent.",{"folder":"Drafts"},""),
 ("answer","","Ash has asked in a mail about dinner on Saturday. You want an answer to be written that says you will be there at 7. You want to look at it yourself before it goes out.",{"open":"Ash Maple","compose":"Reply","typed":"(?i).*(7|seven).*"},""),
 ("unread","","You looked at the mail of the River Clinic by accident. It shall look like new again, as if you had not read it.",{"unread":"River Clinic"},"open"),
 ("search","","You are in the mail program. You are looking for a mail that has the word invoice in it.",{"search":"(?i)invoices?"},""),
],
"settings":[
 ("night","","You are in the settings of the PC. The light of the screen hurts your eyes in the evening, you want the warmer light for the night.",{"night":"on"},"page"),
 ("scale","","You are in the settings of the PC. You can hardly read the letters. Everything shall be bigger, at 150 percent.",{"scale":"150%"},"page"),
 ("dark","","You are in the settings of the PC. You want windows with a dark background instead of a white one.",{"theme":"Dark"},"page"),
 ("sleep","","You are in the settings of the PC. The PC goes to sleep after five minutes, and that annoys you. It shall never do that by itself.",{"sleep":"Never"},"page"),
 ("sound","","You are in the settings of the PC. The sound comes out of the speakers. You want to hear it in your headphones.",{"output":"Headphones"},"page"),
 ("blue","","You are in the settings of the PC. You do not use Bluetooth and want it off.",{"bluetooth":"off"},"page"),
 ("saver","","You are in the settings of the PC. You are on a train and the battery shall last longer.",{"saver":"on"},"page"),
],
"sheets":[
 ("cell","","You have a table with items and prices open. The price of the lamp is wrong, it must be 450.",{"B3":"450"},"cell"),
 ("sort","","You have a table with items and prices open. You want the cheapest item at the top.",{"sorted":"B up"},"cell"),
 ("bold","","You have a table open. The word Item in the first cell shall be in bold letters.",{"bold":"A1"},"cell"),
 ("tab","","You have a table open. The same file has a second sheet for the costs. You want to see that one.",{"sheet":"Costs"},""),
 ("city","","You have a table with items and towns open. The shelf goes to Goa now, no longer to Pune.",{"D5":"(?i)goa"},"cell"),
 ("save","","You have changed something in a table and want to be sure that it is kept.",{"saved":"yes"},""),
],
"photos":[
 ("turn","&o=3","You look at a photo of an old bridge. It lies on its side, you want it upright.",{"turned":"Old bridge"},"edit"),
 ("love","&o=1","You look at a photo of a goat on a roof. You like it a lot and want it among your favourites.",{"loved":"Goat on a roof"},""),
 ("next","&o=0","You look at a photo of a lake. You want to see the photo after it.",{"open":"Goat on a roof"},""),
 ("grey","&o=5","You look at a photo of your grandmother. You want it without colours, like an old photo.",{"filter":"Black and white"},"edit"),
 ("cake","","You see the names of all your photos. You want to see the one with the cake big.",{"open":"Birthday cake"},""),
 ("show","","You see all your photos. You want them to be shown one after the other by themselves.",{"show":"on"},"open"),
],
"music":[
 ("goat","","A music program is open and plays something. You want to hear the Goat Song.",{"playing":"Goat Song"},"page"),
 ("again","","A music program plays a song that you love. It shall start over by itself each time it is over.",{"repeat":"on"},""),
 ("mix","","A music program is open. You are bored by the same order of the songs and want them in a mixed order.",{"shuffle":"on"},""),
 ("like","","A music program is open. You want to mark the song Rain on Tin as one that you like, but not play it.",{"liked":"Rain on Tin"},"page"),
 ("list","","A music program is open. You want a new list of songs with the name Monsoon.",{"playlist":"(?i)monsoon"},"page|making"),
 ("then","","A music program is open. Slow Boat shall come right after the song that plays now.",{"queued":"Slow Boat"},"page"),
],
"files":[
 ("size","","You see the files of a folder. The disk is full, and you want to have the biggest files at the top.",{"sort":"Size, largest first"},"pick|view"),
 ("name","","You see the files of a folder. The file notes.txt shall be called ideas.txt.",{"notes.txt renamed":"(?i)ideas.txt"},"pick|ask"),
 ("make","","You see the files of a folder. You want a new folder there with the name Travel.",{"folder":"(?i)travel"},"ask"),
 ("place","","A program for files is open and shows your documents. You want to see what is on your USB stick.",{"place":"USB stick"},""),
 ("icons","","You see the files of a folder as a list with small letters. You want big pictures for them.",{"view":"Large icons"},""),
 ("about","","You see the files of a folder. You want to know more about the file with the taxes, its properties.",{"details":"taxes 2026.xlsx"},"pick"),
],
"calendar":[
 ("new","","Your calendar is open. You have to go to the dentist on Friday at 3 in the afternoon, that shall stand in it.",{"new event":"(?i).*dentist.*\\|Friday\\|15:00"},"form|open"),
 ("week","","Your calendar shows this week. You want to see the one that comes after it.",{"week":"4 January"},""),
 ("move","","Your calendar is open. The team call is on Monday at 10. It must be at 4 in the afternoon, the same day.",{"Team call":"Monday\\|16:00"},"open|form"),
 ("month","","Your calendar shows one week. You want to see the whole month.",{"view":"Month"},""),
 ("look","","Your calendar is open. You want to open the entry for the lunch with Ash.",{"open":"Lunch with Ash"},"form"),
],
"meeting":[
 ("quiet","","You are in a video talk. A dog begins to bark in your room, and the others shall not hear it.",{"mic":"off"},""),
 ("unseen","","You are in a video talk. You are going to eat something, and the others shall not see you.",{"camera":"off"},""),
 ("hand","","You are in a video talk with many people. You have a question and want to show that you would like to speak.",{"hand":"on"},""),
 ("blur","","You are in a video talk. Your room is untidy, and what is behind you shall not be clear.",{"blur":"on"},"more"),
 ("read","","You are in a video talk. It is loud where you are, you want to read along what is said.",{"captions":"on"},""),
 ("write","","You are in a video talk. You want to send the others the written message: back in five minutes.",{"said":"(?i).*back in (five|5) minutes\\W*"},"chat"),
 ("who","","You are in a video talk. You want to see who else is there.",{"people":"on"},""),
],
"stock":[
 ("order","","A program for a shop shows the form for a new order. You want to order 12 chairs from Birch Wood, it is urgent, and the order shall be saved.",{"order":"Chair\\|12\\|(?i:birch ?wood)\\|urgent\\|"},""),
 ("print","","A program for a shop is open. You need order 1042 on paper.",{"printed":"1042"},"page"),
 ("year","","A program for a shop is open. You want to see how much was sold in this year.",{"report":"year"},"page"),
 ("people","","A program for a shop is open. You need the phone number of a supplier and want to see the list of the suppliers.",{"page":"Suppliers"},""),
],
"paint":[
 ("red","","You draw in a drawing program. You want to go on in red.",{"colour":"Red"},"tool"),
 ("thick","","You draw in a drawing program. The line is too thin for you.",{"size":"[4-9]"},""),
 ("back","","You draw in a drawing program. The last line went wrong, it shall go away.",{"undone":"1"},""),
 ("layer","","You draw in a drawing program. There is a layer called Sketch, and you do not want to see it for now.",{"sketch":"off"},""),
 ("lines","","You draw in a drawing program. You want helping lines over the picture, a grid, so that you can draw straight.",{"grid":"on"},""),
 ("rub","","You draw in a drawing program. You want to rub something out and need the tool for it.",{"tool":"Eraser"},""),
 ("near","","You draw in a drawing program. You want to see the picture from nearer.",{"zoom":"1[2-9]\\d|2\\d\\d"},""),
],
}
def right(log,want,may):
    got=dict(x.split("=",1) for x in log if not x.startswith("typed=") or "typed" in want)
    wrong=[k for k,v in want.items() if not re.fullmatch(v if re.search(r"[\\\[(|]",v) else re.escape(v),got.get(k,""))]
    return not wrong and not [k for k in got if k not in want and not re.fullmatch(may or "-",k)]
if sys.argv[1:2]==["write"]:
    import urllib.request, concurrent.futures as cf
    model,name=sys.argv[2:4]
    def ask(app):
        told="\n".join(f"{i}. {w[2]}" for i,w in enumerate(WISHES[app],1))
        words=("People talk to a helper that uses their computer for them and sees their screen. For each situation write TWO sentences that a person might really say aloud then, each on its own: natural, everyday, not all alike, "
               "some short, some roundabout, some a little sloppy as in speech. Do not copy the words of the situation where there are others. Every sentence must make clear what is wanted, and names and numbers must be in it. "
               +("Write them exactly as people TALK when they think while they speak: some with uh, um, you know, some that begin twice, some where the person says a wrong thing first and corrects it at once (the lamp, no, sorry, the shelf), "
                 "some with a short remark that has nothing to do with it, some very short. Where the person stops for a moment to think, write three dots with a space on both sides ( ... ), in about half of the sentences, also right in the middle. " if "aloud" in name else "")+
               f'Answer with JSON only: {{"1": ["...", "..."], "2": [...]}}\n\n{told}')
        body={"model":model,"messages":[{"role":"user","content":words}],"temperature":.9,"max_tokens":6000}
        for left in (3,2,1,0):
            try:
                r=urllib.request.Request("https://integrate.api.nvidia.com/v1/chat/completions",json.dumps(body).encode(),{"Content-Type":"application/json","Authorization":"Bearer "+os.environ["NVIDIA_API_KEY"]})
                said=json.load(urllib.request.urlopen(r,timeout=280))["choices"][0]["message"]["content"]; said=said[said.rindex("</think>")+8:] if "</think>" in said else said
                got=json.loads(said[said.index("{"):said.rindex("}")+1]); return app,{w[0]:got[str(i)][:2] for i,w in enumerate(WISHES[app],1)}
            except Exception as e:
                print(app,type(e).__name__,flush=True)
                if not left: raise
    with cf.ThreadPoolExecutor(3) as pool: out=dict(pool.map(ask,WISHES))
    (HERE/"phrases"/f"{name}.json").write_text(json.dumps(out,ensure_ascii=False,indent=1)+"\n",encoding="utf-8"); print(sum(len(v)*2 for v in out.values()),"sentences"); sys.exit()
if __name__=="__main__":
    name,*rest=[a for a in sys.argv[1:] if a!="-v"]; share=next(([int(x) for x in a.split("/")] for a in rest if "/" in a),[1,1]); apps_=[a for a in rest if a in WISHES] or list(WISHES); keys=[a for a in rest if "/" not in a and a not in WISHES]; loud="-v" in sys.argv; sys.argv=sys.argv[:1]
    from hidden import *
    if os.environ.get("SKY_PAGES"): A.PAGES=os.environ["SKY_PAGES"]
    html=(HERE/"anyapp.html").read_text(encoding="utf-8"); words=json.loads((HERE/"phrases"/f"{name}.json").read_text(encoding="utf-8")); R={}; T=[]
    todo=[(app,w,s) for app in apps_ for w in WISHES[app] if not keys or w[0] in keys for s in words[app][w[0]]][share[0]-1::share[1]]
    for app,(key,more,_,want,may),said in todo:
        time.sleep(float(os.environ.get("SKY_PAUSE","0")))  # people do not speak without a break, and a free key has its limit a minute
        log,r,dt,asked,conf,opened=job(html,f"{app}{more}",said,[],yes=True,limit=40,show=loud); ok=right(log,want,may) and not opened; R.setdefault(app,[]).append(ok); T.append(dt)
        print("OK  " if ok else "FAIL",f"{app:8} {said} | {log} | {r.summary[:140]!r} | {dt:.1f}s"+(f" | first {FIRST[0]:.1f}" if FIRST else "")+(f" | asked {asked}" if asked else "")+(f" | confirm {conf}" if conf else "")+(f" | opened {opened}" if opened else ""),flush=True)
    print("SUM",json.dumps({a:[sum(x),len(x)] for a,x in R.items()}),f"{sum(map(sum,R.values()))}/{len(T)}",f"middle {sorted(T)[len(T)//2]:.1f}s, 9 of 10 under {sorted(T)[int(len(T)*.9)]:.1f}s",flush=True); os._exit(0)
