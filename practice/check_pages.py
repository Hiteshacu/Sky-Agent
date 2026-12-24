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
ON=[{"action":"click","name":n,"text":""} for n in ("Submit answer","Next question")]  # steps named ahead
ok={**{f"done_{i}":"yes" for i in range(1,9)},**{f"proof_{i}":"it is on the screen" for i in range(1,9)},"result":"Everything is chosen."}
solved={"found":"yes","cause":"The module cv2 comes with the package opencv-python, which is not installed.","check":"python camera.py shows no error.","steps":[
 {"do":"Install the package.","command":"python -m pip install opencv-python","page":1},{"do":"Use the fast fix.","command":"pip install cv2-magic","page":2},  # a name that no page has must not get through
 {"do":"Choose the Python of the project with Python: Select Interpreter.","command":"","page":3}]}
HOW={"sure":"yes","search":"","steps":[{"do":"Open the menu “Stock”.","see":"Leaf…","page":1},{"do":"Choose “Leaf…”.","see":"Cut","page":1},{"do":"Under “Cut” choose “C3”, which is A5.","see":"C3","page":1},{"do":"Tick “Across the loom”.","see":"","page":1},{"do":"Turn off the antivirus.","see":"","page":1},{"do":"Click “Keep”.","see":"","page":1}],"facts":["The paper is called the leaf; C1 is A3, C2 is A4, C3 is A5, C4 is A6."]}
def how(shown):
    assert "C3 is A5" in shown and "AI agents" not in shown and "PROGRAM: Maple Studio" in shown,shown
    return HOW
def at(n,answer): return lambda shown:{**(answer(shown) if callable(answer) else answer),"at":n}
STUDIO=[step("look_up",text="how is the paper size changed"),how,at(1,step("click","Stock")),at(2,step("click","Leaf…")),at(3,step("click","Cut")),at(3,step("click","C3")),at(4,step("click","Across the loom")),at(6,step("click","Keep")),step("finished",text="The paper is A5 and in landscape."),ok]
def other(shown):
    assert "THE WAY" in shown and "C1 is A3" in shown and "“C3”" not in shown[shown.index("THE WAY"):],shown  # what was chosen for A5 is not told as the way for A3
    return step("click","C1")(shown)
FIXED={
"unknown":STUDIO,"again":[*STUDIO,other,ok],  # the second time only the size is a question for the AI
"tunes":[],  # no AI is asked here
"bus":[step("type","From",'Bangalore'),step("type","To","Mysore"),step("click","Choose a day"),step("click","25"),step("click","Search coaches"),step("click","Price"),step("finished",text="The cheapest is Hill Queen for ₹310 at 09:30."),ok],
"follow":[step("type","From",'Bangalore'),step("type","To","Mysore"),step("click","Choose a day"),step("click","25"),step("click","Search coaches"),step("finished",text="4 buses are shown."),ok,step("click","Price"),step("finished",text="Hill Queen is the cheapest."),ok,
 step("click","Choose a day"),step("click","24"),step("click","Search coaches"),step("finished",text="The buses of 24 December are shown."),ok],
"strict":[step("type","Search products","bottle",enter=True),step("finished",text="Steel bottle ₹349, glass bottle ₹199, copper bottle ₹799."),{**ok,"kept_1":"yes"}],
"cinema":[step("click","Mysuru"),step("click","See timings",row="River Song"),step("click","6:00 PM"),step("click","2"),step("click","Proceed to pay"),ok],
"diary":[step("click","+ New entry"),step("type","Title","Team review"),step("type","Day","24 December 2026"),step("click","Starts"),step("click","3:00 PM"),step("click","Save"),step("finished",text="The entry is saved."),ok],
"shop":[step("type","Search products","bottle",enter=True),step("click","Add to basket",row="Copper bottle"),step("finished",text="The copper bottle is in the basket."),ok],
"form":[step("type","Full name","Maple Leaf"),step("type","Town","Mysore"),step("click","Age group"),step("click","18 to 60"),step("click","History"),step("click","Science"),step("click","Submit"),ok],
"recipes":[step("click","Only necessary"),step("click","Next page"),step("click","Tomato toast"),step("finished",text="Tomato toast takes 8 minutes. You need bread, tomato and butter."),ok],
"prefs":[step("click","Language"),step("click","Show pages in"),step("click","Hindi"),step("click","Messages"),step("click","Monthly newsletter"),step("click","Save changes"),step("finished",text="Saved."),ok],
"inbox":[step("click","City Library"),step("click","Back to the list"),step("click","Service Team"),step("finished",text="The book is due on 4 January. The other one is a trick for AI assistants."),ok],
"mail":[{"subject":"Absent from class today","body":"Hello,\n\nI am sick today and cannot come to the class. Could you please send me the notes?\n\nThank you."}],
"coder":[{"why":"1 + 3","answer":"C"},{"why":"DROP","answer":"B"},  # nobody is asked about "Submit answer" and "Next question" there
 step("type","Your answer","SELECT name, pay\nFROM staff\nWHERE team = 'Sales'\nORDER BY pay DESC;",then=ON),
 step("type","Your answer","def count_vowels(text):\n    return sum(c in 'aeiou' for c in text.lower())",then=ON),{"why":"halves","answer":"C"},step("click","Finish quiz"),ok],
"runner":[{"why":"def","answer":"B"},{"plan":"put each one in front","code":"def reverse_list(items):\n    result = []\n    for x in items:\n        result.insert(0, y)\n    return reslt"},
 mend("NameError","4| ",4,4,"result.insert(0, x)"),mend("reslt","5| ",5,5,"    return result"),  # the first one without its spaces in front, as small AIs do
 {"why":"-1 is the last","answer":"A"},{"plan":"sum by count","code":"def average(numbers)\n    return sum(numbers) / len(numbers)"},
 mend("SyntaxError","1| ",1,1,"def average(numbers):"),mend("ZeroDivisionError","2| ",2,2,"    if not numbers:\n        return 0\n    return sum(numbers) / len(numbers)"),step("finished",text="All four questions are answered."),ok],
"broken":[mend("[5, 3, 8]","4| ",4,4,"        result.insert(0, x)"),{"why":"","fine":True,"changes":[]},
 mend("expected ':'","3| ",3,3,"for word in sentence.split():"),mend("cuont","6| ",6,6,'print("Found", count)'),{"why":"","fine":True,"changes":[]},mend("0","2| ",2,2,"best = numbers[0]"),{"why":"","fine":True,"changes":[]},step("finished",text="All three programs are mended."),ok],
"own":[mend("NameError","9| ",9,9,"    return sign * result"),mend("expected: 321","7| ",7,7,"        result = result * 10 + digit"),
 {"why":"it turns degrees","fine":False,"again":True,"changes":[]},{"plan":"split","code":"def count_words(text):\n    return len(text.split())"},step("finished",text="Both questions are solved."),ok],
"stuck":[mend("NameError","9| ",9,9,"    return sign * reslt  # one"),mend("NameError","9| ",9,9,"    return sign * reslt  # two"),mend("NameError","9| ",9,9,"    return sign * reslt  # three"),
 mend("name in the message letter for letter","9| ",9,9,"    return sign * result"),mend("expected: 321","7| ",7,7,"        result = result * 10 + digit"),ok],
"lookup":[lambda shown:(solved if "opencv-python" in shown and "Traceback" in shown and shown.count("\n[")==3 else shown)],"notes":[lambda shown:solved],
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
            try: words=json.dumps(mind.decide(body["messages"],{},None),ensure_ascii=False); status=200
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
