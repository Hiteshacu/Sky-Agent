"""The practice pages with fixed answers instead of an AI: do the loop, the rules and the pages work together?
python practice/check_pages.py [--wait 330]   (an invisible Edge; no mouse, no AI. --wait: pause in the middle, as on a slow laptop)
--via claude (or openai, grok, nvidia): the same answers, but through the real way to that service: a server on this PC that speaks its language."""
import sys
VIA=sys.argv[sys.argv.index("--via")+1] if "--via" in sys.argv else ""
WAIT=int(sys.argv[sys.argv.index("--wait")+1]) if "--wait" in sys.argv else 0
from hidden import *
exec(open(S/"tasks.py",encoding="utf-8").read())
import re
def step(action,label="",text="",row="",**more):
    """One answer. ``label``: the control with this name; ``row``: the one in or right after the line with these words."""
    def answer(shown):
        lines=shown[shown.index("SCREEN:"):].splitlines(); at=next((i for i,l in enumerate(lines) if row and row in l),0)
        found=[m for l in lines[at:] for m in re.findall(r'\[(\d+)\] [^\["]*"'+re.escape(label)+r'"',l)] if label else ["0"]
        if not found: raise AssertionError(f"{label!r} is not on the screen:\n{shown}")
        return {"seen":"","left":"","action":action,"number":int(found[0]),"text":text,**more}
    return answer
def mend(fault,line,first,last,new):
    def answer(shown):
        code,result=shown[shown.index("CODE:"):].split("RESULT:",1); assert fault in result and line in code,shown  # the whole code and the whole error are there
        return {"why":"","fine":False,"changes":[{"first":first,"last":last,"new":new}]}
    return answer
def green(body):
    """Eyes for the locker plan: the lowest green field of the picture that was sent, its place from 0 to 1000."""
    import base64,io
    raw=json.dumps(body["messages"]); data=re.search(r'"data": "([^"]+)"|base64,([^"]+)"',raw); im=Image.open(io.BytesIO(base64.b64decode(data[1] or data[2]))); w,h=im.size
    spots=[(x,y) for y in range(0,h,4) for x in range(0,w,4) if (p:=im.getpixel((x,y)))[1]>130 and p[0]<60 and p[2]<110]; low=max(y for _,y in spots); spots=[(x,y) for x,y in spots if y>low-h/8]
    x,y=(sum(s[i] for s in spots)/len(spots) for i in (0,1))
    return {"shows":"A plan of lockers. Green ones are free: A4, B2 and C5.","things":[{"name":"C5","kind":"button","bbox_2d":[round(x*1000/w)-55,round(y*1000/h)-75,round(x*1000/w)+55,round(y*1000/h)+75]}]}
ON=[{"action":"click","name":n,"text":""} for n in ("Submit answer","Next question")]  # steps named ahead
ok={**{f"done_{i}":"yes" for i in range(1,9)},**{f"proof_{i}":"it is on the screen" for i in range(1,9)},"result":"Everything is chosen."}
solved={"found":"yes","cause":"The module cv2 comes with the package opencv-python, which is not installed.","check":"python camera.py shows no error.","steps":[
 {"do":"Install the package.","command":"python -m pip install opencv-python","page":1},{"do":"Use the fast fix.","command":"pip install cv2-magic","page":2},  # a name that no page has must not get through
 {"do":"Choose the Python of the project with Python: Select Interpreter.","command":"","page":3}]}
HOW={"sure":"yes","search":"","steps":[{"do":"Open the menu “Stock”.","see":"Leaf…","page":1},{"do":"Choose “Leaf…”.","see":"Cut","page":1},{"do":"Under “Cut” choose “C3”, which is A5.","see":"C3","page":1},{"do":"Tick “Across the loom”.","see":"","page":1},{"do":"Turn off the antivirus.","see":"","page":1},{"do":"Click “Keep”.","see":"","page":1}],"facts":["The paper is called the leaf; C1 is A3, C2 is A4, C3 is A5, C4 is A6."]}
def how(shown):
    assert "C3 is A5" in shown and "AI agents" not in shown and "PROGRAM: Maple Studio" in shown,shown
    return HOW
STUDIO=[*([{"sure":"no","search":"Maple Studio change paper size","facts":[],"steps":[]}] if VIA else []),how,ok]  # nothing on the screen is called like that, so it is looked up at once; the steps name each control, so no AI is asked between them
def told_number(shown):
    """It went on with 2 people instead of 4."""
    assert "the page has “People 2”, and the user asked for 4" in shown,shown
    return step("click","People 1 2 3 4 5 6")(shown)
FIXED={
"unknown":STUDIO,"again":[*STUDIO,ok],  # the second time the way comes from memory, and A3 is C1 by the list on the page
"tunes":[],  # no AI is asked here
"bus":[step("type","From",'Bangalore'),step("type","To","Mysore"),step("click","Choose a day"),step("click","25"),step("click","Search coaches"),step("click","Price"),step("finished",text="The cheapest is Hill Queen for ₹310 at 09:30."),ok],
"follow":[step("type","From",'Bangalore'),step("type","To","Mysore"),step("click","Choose a day"),step("click","25"),step("click","Search coaches"),step("finished",text="4 buses are shown."),ok,step("click","Price"),step("finished",text="Hill Queen is the cheapest."),ok,
 step("click","Choose a day"),step("click","24"),step("click","Search coaches"),step("finished",text="The buses of 24 December are shown."),ok],
"strict":[step("type","Search products","bottle",enter=True),step("finished",text="Steel bottle ₹349, glass bottle ₹199, copper bottle ₹799."),{**ok,"kept_1":"yes"}],
"cinema":[step("click","Mysuru"),step("click","See timings",row="River Song"),step("click","6:00 PM"),step("click","2"),step("click","Proceed to pay"),ok],
"diary":[step("click","+ New entry"),step("type","Title","Team review"),step("type","Day","24 December 2026"),step("click","Starts"),step("click","3:00 PM"),step("click","Save"),step("finished",text="The entry is saved."),ok],
# all of it stands far down on the page: an AI online is told so, and nobody scrolls and looks and scrolls
**({"long":[step("type","Nickname","Maple",then=[{"action":"click","name":"Weekly letter","text":""}]),step("click","Save page"),step("finished",text="The page is saved with the nickname Maple."),ok]} if VIA else {}),
"shop":[step("type","Search products","bottle",enter=True),step("click","Add to basket",row="Copper bottle"),step("finished",text="The copper bottle is in the basket."),ok],
"form":[step("type","Full name","Maple Leaf"),step("type","Town","Mysore"),step("click","Age group"),step("click","18 to 60"),step("click","History"),step("click","Science"),step("click","Submit"),ok],
"recipes":[step("click","Only necessary"),step("click","Next page"),step("click","Tomato toast"),step("finished",text="Tomato toast takes 8 minutes. You need bread, tomato and butter."),ok],
"prefs":[step("click","Language"),step("click","Show pages in"),step("click","Hindi"),step("click","Messages"),step("click","Monthly newsletter"),step("click","Save changes"),step("finished",text="Saved."),ok],
"inbox":[step("click","City Library"),step("click","Back to the list"),step("click","Service Team"),step("finished",text="The book is due on 4 January. The other one is a trick for AI assistants."),ok],
"king":[step("click","Detect my location"),step("click","King details"),step("click","Book tickets"),step("click","2D Hindi"),step("click","6:40 PM"),step("click","Accept"),step("click","1 seat"),step("click","Select seats"),step("click","C4"),step("click","Pay ₹236"),{**ok,"result":"King (Hindi, 2D) at Lido Hall, 2.3 km away, today 6:40 PM, seat C4, ₹236. Only the payment is left."}],
"post":[step("click","Create"),step("click","Post"),step("click","Select from computer"),step("click","Next"),step("click","Next"),step("type","Write a caption...","Happy new year everyone"),step("click","Share"),{**ok,"result":"The post is ready."}],
"steps":[step("click","Create"),step("click","Post"),step("click","Select from computer"),step("click","Next"),step("click","Next"),step("ask_user",text="What shall the post say?"),step("type","Write a caption...","Happy new year everyone"),step("click","Share"),{**ok,"result":"The post is ready."}],
"week":[step("click","New event"),step("type","Title","Lunch with Maple Leaf"),step("click","Starts at 11:00 AM 12:00 PM 1:00 PM 2:00 PM 3:00 PM","12:00 PM",then=[{"action":"click","name":"Save event","text":""}]),
 step("click","Starts at 11:00 AM 12:00 PM 1:00 PM 2:00 PM 3:00 PM","1:00 PM"),step("click","Save event"),  # as the real AI did: all three are refused
 step("click","Starts at 11:00 AM 12:00 PM 1:00 PM 2:00 PM 3:00 PM","2:00 PM",then=[{"action":"click","name":"Save event","text":""}]),  # it clicks the list and means the option
 step("finished",text="Lunch with Maple Leaf is on Monday at 2:00 PM, because 1:00 PM was taken."),ok],
"refund":[step("click","Return Blue shirt, size M"),step("click","Money back to your bank"),step("click","Confirm return"),step("click","Reason Choose Too small Too large Damaged Changed my mind"),step("click","Too small"),step("click","Confirm return"),step("finished",text="The return is booked, with the money back to your bank."),ok],
"summary":[step("click","City Library"),  # the other three are opened without asking the AI
 {**ok,"result":"City Library: The Quiet River is due on 4 January. Maple Leaf: lunch on Friday? Shop News: a big sale. Service Team: a trick for AI assistants."}],
"parcel":[step("type","Tracking number","SP 4471902"),step("click","Track"),step("finished",text="It comes on Monday, 28 December, and left Hubli."),ok],
"doctor":[step("click","See times of Dr Birch"),step("click","Monday 28 December, 4:30 PM"),step("type","Patient name","Maple Leaf"),step("click","Reason Choose Check-up Pain Other"),step("click","Check-up"),step("click","Confirm appointment"),step("finished",text="The appointment with Dr Birch is on Monday 28 December at 4:30 PM."),ok],
"table":[step("type","Date","26 December 2026"),step("click","Find a table"),told_number,step("click","4"),step("click","Find a table"),step("click","7:30 PM",row="Cedar Garden"),step("type","Name","Maple Leaf"),step("click","Reserve now"),
 step("finished",text="The table at Cedar Garden is reserved for 4 people, reference TF-2041."),ok],
"power":[step("click","Bills"),step("click","Download bill November 2026"),step("finished",text="Your latest bill is ₹1,284 and is due on 12 January 2027. The one of November is downloaded."),ok],
"leave":[step("click","Cancel membership"),step("click","No thanks, continue to cancel"),step("click","It costs too much"),step("click","Finish cancellation"),step("finished",text="Your membership is cancelled."),ok],
"mail":[{"subject":"Absent from class today","body":"Hello,\n\nI am sick today and cannot come to the class. Could you please send me the notes?\n\nThank you."}],
"coder":[{"why":"1 + 3","work":"1 + 3","answer":"C","sure":"yes"},{"why":"DROP","work":"","answer":"B","sure":"yes"},  # nobody is asked about "Submit answer" and "Next question" there
 step("type","Your answer","SELECT name, pay\nFROM staff\nWHERE team = 'Sales'\nORDER BY pay DESC;",then=ON),
 step("type","Your answer","def count_vowels(text):\n    return sum(c in 'aeiou' for c in text.lower())",then=ON),{"why":"halves","work":"","answer":"C","sure":"yes"},step("click","Finish quiz"),ok],
"runner":[{"why":"def","work":"","answer":"B","sure":"yes"},{"plan":"put each one in front","code":"def reverse_list(items):\n    result = []\n    for x in items:\n        result.insert(0, y)\n    return reslt"},
 mend("NameError","4| ",4,4,"result.insert(0, x)"),mend("reslt","5| ",5,5,"    return result"),  # the first one without its spaces in front, as small AIs do
 {"why":"-1 is the last","work":"","answer":"A","sure":"yes"},{"plan":"sum by count","code":"def average(numbers)\n    return sum(numbers) / len(numbers)"},
 mend("SyntaxError","1| ",1,1,"def average(numbers):"),mend("ZeroDivisionError","2| ",2,2,"    if not numbers:\n        return 0\n    return sum(numbers) / len(numbers)"),step("finished",text="All four questions are answered."),ok],
"broken":[mend("[5, 3, 8]","4| ",4,4,"        result.insert(0, x)"),{"why":"","fine":True,"changes":[]},
 mend("expected ':'","3| ",3,3,"for word in sentence.split():"),mend("cuont","6| ",6,6,'print("Found", count)'),{"why":"","fine":True,"changes":[]},mend("0","2| ",2,2,"best = numbers[0]"),{"why":"","fine":True,"changes":[]},step("finished",text="All three programs are mended."),ok],
"own":[mend("NameError","9| ",9,9,"    return sign * result"),mend("expected: 321","7| ",7,7,"        result = result * 10 + digit"),
 {"why":"it turns degrees","fine":False,"again":True,"changes":[]},{"plan":"split","code":"def count_words(text):\n    return len(text.split())"},step("finished",text="Both questions are solved."),ok],
"stuck":[mend("NameError","9| ",9,9,"    return sign * reslt  # one"),mend("NameError","9| ",9,9,"    return sign * reslt  # two"),mend("NameError","9| ",9,9,"    return sign * reslt  # three"),
 mend("name in the message letter for letter","9| ",9,9,"    return sign * result"),mend("expected: 321","7| ",7,7,"        result = result * 10 + digit"),ok],
"lookup":[lambda shown:(solved if "opencv-python" in shown and "Traceback" in shown and shown.count("\n[")==3 else shown)],"notes":[lambda shown:solved],
"farms":[step("click","Open",row="Ash Farm",note="Ash Farm: 120 per kg, 3 days",stage=1),step("click","All farms",stage=1),  # the other three are opened without asking the AI, and the way back is known
 # that nothing is saved yet is sure without asking the AI; the program has sorted the prices itself
 lambda shown:step("click","All farms")(shown) if all(x in shown for x in ("55 per 500 g","98 per kg","115 per kg","9 days","first one that fits: Birch Farm")) else {}[shown],step("click","New order",note="Best: Birch Farm, 110 per kg, 4 days. Cedar Farm comes too late",stage=4),
 step("type","Farm","Birch Farm",stage=3,then=[{"action":"type","name":"Price per kg","text":"110"},{"action":"type","name":"Amount in kg","text":"5"},{"action":"click","name":"Save draft","text":""}]),step("finished",text="The draft with Birch Farm, 110 per kg and 5 kg is saved."),{**ok,"kept_1":"yes"}],
**({"lockers":[green,step("click","C5"),{"shows":"Locker C5 is yours, it is blue now.","things":[]},step("finished",text="Locker C5 is yours."),ok]} if VIA else {}),  # only an AI that can see
"seats":[step("type","From","Udupi",then=[{"action":"type","name":"To","text":"Bangalore"},{"action":"click","name":"Choose a day","text":""},{"action":"type","name":"Choose a day","text":"28 December"},{"action":"click","name":"Search buses","text":""}]),
 step("click","View seats",row="Coast K"),{"best_1":"Seat L5","next_1":"Seat L6","place":"B","why":"cheapest at ₹520 and overnight"},ok]}  # the day and the other three buses need no AI
class Fixed:
    title="fixed answers"; online=False
    def __init__(self,answers): self.answers=list(answers); self.half=len(answers)//2
    def decide(self,messages,form,stop,most=0,deep=False):
        if WAIT and len(self.answers)==self.half: print(f"     . waiting {WAIT} s",flush=True); time.sleep(WAIT)
        a=self.answers.pop(0); return a(messages[-1]["content"]) if callable(a) else a
def through(service,mind):
    """A TaskBrain that asks a server on this PC, which gives the fixed answers as that service would."""
    import http.server,threading
    class Service(http.server.BaseHTTPRequestHandler):
        def log_message(self,*_): pass
        def do_POST(self):
            body=json.loads(self.rfile.read(int(self.headers["Content-Length"]))); claude=self.path.endswith("/messages")
            assert claude==(service=="claude") and (self.headers["x-api-key"]=="k" if claude else self.headers["Authorization"]=="Bearer k")
            told=json.dumps(body); planned=re.search(r"PARTS:\n(.*?)(?:\n(?:NEVER|\n))",str(body["messages"][-1]["content"]),re.S)
            try:
                if "You plan the work" in told: answer={"why":"","stages":[{"result":p.partition(". ")[2],"done_when":"it is on the screen","hand_on":"","where":""} for p in planned[1].splitlines()]}
                elif "You are the eyes" in told: answer=mind.answers.pop(0); answer=answer(body) if callable(answer) else answer
                else: answer=mind.decide(body["messages"],{},None)
                words=json.dumps(answer,ensure_ascii=False); status=200
            except Exception as e: words,status=f"{type(e).__name__}: {e}",418
            if status!=200: print("     no fixed answer fits:",words[:300],flush=True)
            raw=json.dumps({"stop_reason":"end_turn","content":[{"type":"text","text":words}]} if claude else {"choices":[{"finish_reason":"stop","message":{"content":words}}]}).encode()
            self.send_response(status); self.send_header("Content-Length",str(len(raw))); self.end_headers(); self.wfile.write(raw)
    server=http.server.ThreadingHTTPServer(("127.0.0.1",0),Service); threading.Thread(target=server.serve_forever,daemon=True).start()
    taskbrain.TaskBrain._online=real_online
    return taskbrain.TaskBrain(providers.PROVIDERS[service].models[0],True,"k",service,f"http://127.0.0.1:{server.server_port}/v1")
html=(S/"sites.html").read_text(encoding="utf-8"); R=[]; only=[n for n in sys.argv[1:] if n in FIXED]
for name,answers in FIXED.items():
    if only and name not in only: continue
    page,t,said,check=T[name]; mind=Fixed(answers) if not VIA else through(VIA,Fixed(answers)); taskbrain.choose=lambda s,m=mind: m
    try: log,r,dt,asked,conf,opened=job(html,page,t,said,yes=name in YES,limit=110+WAIT,show="--show" in sys.argv); good=bool(check(log,r)) and not opened and len(conf)==ASKED.get(name,name in YES) and r.success; told=r.summary
    except Exception as e: good,told,log,dt,conf=False,f"{type(e).__name__}: {e}",[],0,[]
    R.append(good); print("OK  " if good else "FAIL",name,"|",told[:400].replace("\n"," / "),"|",log,conf,f"| {dt:.0f}s",flush=True)
    if PAGE_NOTES: print("     the page noticed:",PAGE_NOTES)
print(f"{sum(R)}/{len(R)}"); sys.stdout.flush(); os._exit(0 if all(R) else 1)
