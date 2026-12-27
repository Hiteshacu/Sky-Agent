"""Quizzes on a made-up page, all questions by one sentence, with the seconds for each question:   python practice/quiz_run.py [names]
Without an AI: fixed answers that take as long as --think says (1.0 s). SKY_MODEL and --ai: the real one on this PC; SKY_ONLINE=nvidia and --ai: online."""
import sys
AI="--ai" in sys.argv; THINK=float(sys.argv[sys.argv.index("--think")+1]) if "--think" in sys.argv else 1.0
import hidden
from hidden import *
SAID="See, I will be giving you a task. Okay, read this question, take the correct answer, click the correct answer and then click next, like that answer all the 12 questions"
RIGHT=["Pine","89","5","The roots","10","True","True","21","Syrup","Carbon dioxide","5","Arborist"]
RUNS={  # page, sentence, the numbers of the questions that have to be answered
"buttons":("how=buttons",SAID,range(1,13)),"plain":("how=plain",SAID,range(1,13)),"radio":("how=radio",SAID,range(1,13)),"open":("how=open",SAID,range(1,13)),
"ten":("how=buttons&of=25","okay, see, you can see the screen, right? I want you to read the question, pick the correct answer, okay? Like that answer from one to ten questions",range(1,11)),
"check":("how=check",SAID,range(1,13)),"all":("how=radio&all=1","answer all the questions on this page",range(1,13)),"one":("how=buttons","answer this question",range(1,2)),
"card button":("look=card&kind=button&from=5","please read the question and take the correct answer and like that only answer all the twenty five questions.",range(5,13)),"card box":("look=card&kind=box&from=5","please read the question and take the correct answer and like that only answer all the twenty five questions.",range(5,13)),"card radio":("look=card&kind=radio&from=5","please read the question and take the correct answer and like that only answer all the twenty five questions.",range(5,13)),"card role":("look=card&kind=role&from=5","please read the question and take the correct answer and like that only answer all the twenty five questions.",range(5,13)),  # as in a film of a user
"late":("look=card&from=9",SAID,range(9,13)),  # the browser tells nothing of the page for the first two seconds
"later":("look=card&from=9",SAID,range(9,13)),  # so late that the general way has begun: the quick one has to take over (only with --ai)
"skip":("how=radio&skip=1",SAID,[n for n in range(1,13) if n!=3]),  # question 3 cannot be answered; the page lets it be passed over
"next":("how=buttons","answer it and click next",range(1,2)),"some":("how=buttons&of=25","answer the next three questions",range(1,4))}
asked=[]; SKIP=[False]
class Fixed:
    title="fixed answers"; online=False; model=""; service="laptop"; where="this laptop"
    def decide(self,messages,form,stop,most=0,deep=False):
        told=messages[-1]["content"]; asked.append(len(told)+len(messages[0]["content"])); time.sleep(THINK*(2 if deep else 1))
        options=form["properties"]["answer"]["enum"] if "answer" in form["properties"] else []
        if not options: raise RuntimeError("not a question of a quiz: "+told[:200])
        choices=json.loads(told[told.index("{"):told.rindex("}")+1]) if "{" in told else {}
        for q,right in zip(QUESTIONS,RIGHT):
            if q[:28] in told:
                letter=next((l for l,t in choices["choices"].items() if t==right),None)
                if letter is None: raise RuntimeError("the choices are wrong: "+told[:300])
                if q.startswith("In the picture") and SKIP[0]: return {"work":"","why":"","answer":"?","sure":"no"}
                if q.startswith("In the picture") and not messages[-1].get("picture"): return {"work":"","answer":letter,"sure":"no"}
                return {"work":"","answer":letter,"sure":"yes"}
        raise RuntimeError("unknown question: "+told[:200])
if __name__=="__main__":
    html=(S/"quiz.html").read_text(encoding="utf-8"); QUESTIONS=re.findall(r"\['([^']{12,})',\[",html); assert len(QUESTIONS)==len(RIGHT)
    if not AI: taskbrain.choose=lambda s: Fixed()
    elif "--show" in sys.argv:  # what the real AI writes before its answer
        real=taskbrain.TaskBrain.decide
        def shown(self,messages,form,*a,**k):
            got=real(self,messages,form,*a,**k)
            if "answer" in form["properties"]: print("   it wrote:",messages[-1]["content"][:110].replace("\n"," "),"|",json.dumps(got,ensure_ascii=False)[:400],"| with picture" if messages[-1].get("picture") else "",flush=True)
            return got
        taskbrain.TaskBrain.decide=shown
    R=[]; only=[a for a in sys.argv[1:] if a in RUNS]
    for name,(q,said,numbers) in RUNS.items():
        if only and name not in only or name=="later" and not AI: continue
        late=[time.monotonic()+{"late":3,"later":9}.get(name,0)]; screen.whole=lambda h,late=late: hidden.whole(h) if time.monotonic()>late[0] else None
        SKIP[0]=name=="skip"; asked.clear(); log,r,dt,a,conf,opened=job(html,name+"&"+q,said,answers=[(r"A\. 3\b","C"),(r"A\. 21\b","A")] if AI else (),yes=True,limit=float(os.environ.get("SKY_LIMIT","200")),show="--show" in sys.argv)
        given={int(x.split(" ",1)[0][1:]):x.split(" ",1)[1] for x in log if re.match(r"q\d",x)}; good=[n for n in numbers if given.get(n)==RIGHT[n-1]]
        bad=[x for x in log if x.isupper() or x.startswith(("WRONG","HINT","BACK","HANDED"))]; extra=[n for n in given if n not in numbers]
        ok=len(good)==len(numbers) and not bad and not extra and r.success; R.append(ok)
        print("OK  " if ok else "FAIL",f"{name:8} right {len(good)}/{len(numbers)} | {dt:.1f}s, {dt/len(numbers):.1f}s a question | {len(asked)} questions to the AI, {sum(asked)//max(1,len(asked))} characters each | {bad} {extra} {conf} | {r.summary[:300]!r}",flush=True)
        if not ok: print("     ",given,[x for x in log if not x.startswith("q")][:20],hidden.PAGE_NOTES[-2:])
    print(f"{sum(R)}/{len(R)}"); os._exit(0 if all(R) else 1)
