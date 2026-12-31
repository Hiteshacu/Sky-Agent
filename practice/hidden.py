"""Tests of longer tasks WITHOUT the user's mouse, keyboard or screen: an invisible Edge of its own runs the page, a script
in the page tells what is on it, and Sky's clicks and keys go only to that page.
SKY_BROWSER: another Chromium instead of Edge. SKY_MODEL: a model in Ollama. SKY_TRACE: a file for what the AI saw and answered. SKY_ONLINE=claude (or openai, grok, nvidia; 1 = nvidia): the online AI (own: any address in SKY_ADDRESS, else Ollama on this PC, asked as if it were an online service), with the key in ANTHROPIC_API_KEY, OPENAI_API_KEY, XAI_API_KEY or NVIDIA_API_KEY; only these made-up pages are sent. SKY_SLOW=20: twenty times as much time, for a computer without a graphics card."""
import re, base64, io, contextlib, sys, time, threading, http.server, subprocess, pathlib, json, os, queue, tempfile
S=pathlib.Path(__file__).resolve().parent; sys.path.insert(0,str(S.parent))
from PIL import Image, ImageDraw
from run_python import run_python
from skyagent import graph, apps, aware, agent as am, config, inputs, media, screen, sight, skills, providers, taskbrain, tasker, travel, winapi, ocr
from skyagent.winapi import Rect
from skyagent.inputs import Control
def refuse(*a,**k): raise AssertionError("a real input was about to be sent")
inputs._send=refuse; inputs.release_modifiers=lambda: None; winapi.focus_window=lambda *a,**k: True
ONLINE=os.environ.get("SKY_ONLINE","").replace("1","nvidia")
def go_online(s):  # a cloud session may add the key itself on the way
    if ONLINE=="own": s.task_ai,s.task_service,s.task_model,s.own_api_address,s.own_api_key="online","own",os.environ["SKY_MODEL"],os.environ.get("SKY_ADDRESS","http://localhost:11434/v1"),os.environ.get("SKY_KEY","ollama"); return
    s.task_ai,s.task_service,s.task_model="online",ONLINE,os.environ.get("SKY_MODEL",""); setattr(s,f"{ONLINE}_api_key",os.environ.get(providers.PROVIDERS[ONLINE].key_names[0]) or "kept-by-the-network")
real_online=taskbrain.TaskBrain._online
if not ONLINE: taskbrain.TaskBrain._online=refuse
ocr.lines=lambda *a,**k: []
import datetime as real_time  # the made-up pages show December 2026: on the day after, "24 December" would rightly mean the next year
class Then(real_time.datetime):
    @classmethod
    def now(cls,tz=None): return cls.combine(real_time.date(2026,12,20),real_time.datetime.now().time())
class Day(real_time.date):
    @classmethod
    def today(cls): return cls(2026,12,20)
tasker.datetime,tasker.date,travel.date=Then,Day,Day
W=900001; PAGE=None; PAGE_NOTES=[]; SLOW=float(os.environ.get('SKY_SLOW','1')); tasker.MINUTES*=SLOW
JS=r"""<script>(()=>{let focus=null;document.addEventListener('click',e=>{if(e.target.type=='file'){e.preventDefault();window.__pick=e.target}},true);
window.__give=names=>{const d=new DataTransfer();names.forEach(n=>d.items.add(new File(['x'],n,{type:'image/png'})));const p=window.__pick;window.__pick=null;p.files=d.files;p.dispatchEvent(new Event('change',{bubbles:true}))};const seen=r=>r.width>1&&r.height>1&&r.bottom>0&&r.top<innerHeight&&r.right>0&&r.left<innerWidth;
const above=(e,r)=>{const x=Math.min(innerWidth-1,Math.max(0,r.left+r.width/2)),y=Math.min(innerHeight-1,Math.max(0,r.top+r.height/2)),t=document.elementFromPoint(x,y);return t&&(e===t||e.contains(t)||t.contains(e))};
function snap(all){const N=new Map();if(all){const z=document.createTreeWalker(document.body,NodeFilter.SHOW_ALL);let i=0;for(let n;n=z.nextNode();)N.set(n,i++)}const vis=all?r=>r.width>1&&r.height>1:seen,top=all?()=>true:above;const els=[],texts=[];const R=r=>[r.left,r.top,r.right,r.bottom].map(Math.round);
document.querySelectorAll('input,textarea,select,button,a,[role],[contenteditable]').forEach(e=>{const r=e.getBoundingClientRect();if(!vis(r)||!top(e,r))return;const t=e.type,tag=e.tagName;let href=tag=='A'?e.href:'',kind=e.getAttribute('role')||'',name=(e.getAttribute('aria-label')||(e.labels&&e.labels[0]&&e.labels[0].innerText)||e.placeholder||'').trim(),value=null,sel=null,edit=false;
if(kind=='option')kind='listitem';if(tag=='SELECT'){kind='combobox';value=e.selectedOptions[0]?.text}else if(t=='checkbox'||t=='radio'){kind=t;sel=e.checked}else if(tag=='INPUT'||tag=='TEXTAREA'||e.isContentEditable){kind='edit';edit=!e.readOnly;value=e.value??e.innerText}else if(tag=='A'){kind='link';value=href;name=name||e.innerText}else {kind=kind||'button';name=name||e.innerText;value=e.getAttribute('aria-valuetext');const on=e.getAttribute('aria-pressed')??e.getAttribute('aria-checked')??e.getAttribute('aria-selected');sel=on===null?null:on=='true'}
els.push({n:N.get(e)||0,kind,name:name.replace(/\s+/g,' ').trim(),rect:R(r),value,sel,edit,focus:document.activeElement===e,password:t=='password',off:!!e.disabled})});
const w=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);for(let n;n=w.nextNode();){const s=n.textContent.replace(/\s+/g,' ').trim();if(!s||/SCRIPT|STYLE|OPTION/.test(n.parentElement.tagName)||n.parentElement.closest('button,a,select'))continue;const g=document.createRange();g.selectNodeContents(n);const r=g.getBoundingClientRect();if(vis(r)&&top(n.parentElement,r))texts.push([R(r),s,getComputedStyle(n.parentElement.closest('.opt')||n.parentElement).backgroundColor,R((n.parentElement.closest('.opt')||n.parentElement).getBoundingClientRect()),N.get(n)||0])}
const blocks={};document.querySelectorAll('pre').forEach(p=>{const raw=p.innerText;if(raw.includes('\n'))blocks[raw.replace(/\s+/g,' ').trim()]=raw});
return{pick:!!window.__pick,canvas:[...document.querySelectorAll('canvas')].map(c=>[R(c.getBoundingClientRect()),c.toDataURL()]).concat([...document.querySelectorAll('img[src^="data:image/png"]')].map(c=>[R(c.getBoundingClientRect()),c.src])),blocks,clip:window.__clip||'',copies:window.__copies||0,page:document.body.innerText,inBox:/INPUT|TEXTAREA/.test(document.activeElement?.tagName||''),title:document.title,url:(window.__site||location.origin)+location.pathname+location.search,w:innerWidth,h:innerHeight,els,texts,y:scrollY,max:document.documentElement.scrollHeight-innerHeight}}
function click(x,y){const e=document.elementFromPoint(x,y);if(!e)return;document.querySelectorAll('.pop').forEach(p=>{if(!p.contains(e))p.remove()});const b=e.closest('button,input,select,a,textarea,label')||e;if(b.disabled)return;if(b.tagName=='SELECT'){const r=b.getBoundingClientRect(),p=document.createElement('div');p.className='pop';p.style.cssText=`position:fixed;left:${r.left}px;top:${Math.min(r.bottom,innerHeight-26*b.options.length)}px;background:#fff;border:1px solid #333;z-index:99`;[...b.options].forEach((o,i)=>{const d=document.createElement('div');d.setAttribute('role','option');d.textContent=o.text;d.style.cssText='height:24px;min-width:140px';d.onclick=ev=>{ev.stopPropagation();b.selectedIndex=i;b.dispatchEvent(new Event('input',{bubbles:true}));b.dispatchEvent(new Event('change',{bubbles:true}));p.remove()};p.append(d)});document.body.append(p);return}
if(/INPUT|TEXTAREA/.test(b.tagName))b.focus();else document.activeElement.blur?.();e.tagName=='CANVAS'||e.getAttribute('role')=='slider'?e.dispatchEvent(new MouseEvent('click',{clientX:x,clientY:y,bubbles:true})):e.click()}
function type(t){const e=document.activeElement;if(!e||e.readOnly||!('value' in e))return;if(window.__all){e.value='';window.__all=0}e.value+=t;e.dispatchEvent(new Event('input',{bubbles:true}))}
const fire=e=>e.dispatchEvent(new Event('input',{bubbles:true}));
function keyInBox(e,k){const v=e.value,back=e.selectionDirection=='backward',s=e.selectionStart,t=e.selectionEnd,to=back?s:t,from=back?t:s,sh=k.startsWith('shift+'),b=k.replace(/^shift\+/,'');
const begin=i=>v.lastIndexOf('\n',i-1)+1,end=i=>{const j=v.indexOf('\n',i);return j<0?v.length:j};let p=null;
if(b=='ctrl+home')p=0;if(b=='ctrl+end')p=v.length;if(b=='home')p=begin(to);if(b=='end')p=end(to);if(b=='left')p=Math.max(0,to-1);if(b=='right')p=!sh&&s!=t?t:Math.min(v.length,to+1);
if(b=='down'){const n=end(to)+1;p=n>v.length?v.length:Math.min(end(n),n+to-begin(to))}if(b=='up'){const c=begin(to);p=c?Math.min(c-1,begin(c-1)+to-c):0}
if(p!==null){sh?e.setSelectionRange(Math.min(p,from),Math.max(p,from),p<from?'backward':'forward'):e.setSelectionRange(p,p);return true}
if(k=='ctrl+a'){e.select();window.__all=1;return true}if(k=='ctrl+c'){if(s!=t){window.__clip=v.slice(s,t);window.__copies=(window.__copies||0)+1}return true}
if(k=='ctrl+v'){e.setRangeText(window.__clip||'',s,t,'end');window.__all=0;fire(e);return true}if(k=='delete'){e.setRangeText('',s,s==t?t+1:t,'end');window.__all=0;fire(e);return true}window.__all=0;return false}
function key(k){const e=document.activeElement||document.body;if(e.tagName=='TEXTAREA'&&!/^(enter|esc|tab|backspace|alt.*)$/.test(k)&&keyInBox(e,k))return;if(k=='ctrl+a'){window.__all=1;return}if(k=='alt+left'){history.back();return}const n={f2:'F2',enter:'Enter',esc:'Escape',tab:'Tab',down:'ArrowDown',up:'ArrowUp',right:'ArrowRight',left:'ArrowLeft','shift+n':'N','shift+p':'P','shift+.':'>','shift+,':'<',backspace:'Backspace'}[k]||k;if(k=='backspace'&&'value' in e){e.value=window.__all?'':e.value.slice(0,-1);window.__all=0;e.dispatchEvent(new Event('input',{bubbles:true}))}if(k=='tab'){const f=[...document.querySelectorAll('input,select,button,textarea')];f[(f.indexOf(e)+1)%f.length]?.focus()}e.dispatchEvent(new KeyboardEvent('keydown',{key:n,bubbles:true}))}
(async()=>{let out=null;for(;;){try{const c=await(await fetch('/cmd',{method:'POST',body:JSON.stringify(out)})).json();out=null;if(c){let error='';try{if(c.do=='click')click(c.x,c.y);if(c.do=='type')type(c.t);if(c.do=='give')__give(c.t);if(c.do=='clip')window.__clip=c.t;if(c.do=='key')key(c.t);if(c.do=='scroll')scrollBy(0,c.t);if(c.do=='go'){location.href=c.t;await new Promise(()=>{})}}catch(e){error=c.do+': '+e}if(c.do!='snap')await new Promise(r=>setTimeout(r,60));out={id:c.id,error,snap:snap(c.all)}}}catch(e){await new Promise(r=>setTimeout(r,300))}}})()})()</script>"""
class Page:
    def __init__(self, html):
        self.q=queue.Queue(); self.got={}; self.cv=threading.Condition(); self.state={}; self.n=self.loads=0; me=self
        class H(http.server.BaseHTTPRequestHandler):
            def log_message(s,*a): pass
            def do_GET(s):
                me.loads+=s.path.startswith("/x"); s.send_response(200); s.send_header("Content-Type","text/html; charset=utf-8"); s.end_headers(); s.wfile.write(html.encode()+JS.encode())
            def do_POST(s):
                d=json.loads(s.rfile.read(int(s.headers["Content-Length"])) or b"null"); r=b""
                if s.path=="/state": me.state.update(d if d.get("log")!=me.state.get("log",[])[:len(d.get("log") or [])] or not d.get("log") else {})  # an older report may come in later
                elif s.path=="/run": r=json.dumps(run_python(d["code"],d.get("tests",""))).encode()
                else:
                    if d:
                        if d.get("error"): PAGE_NOTES.append(d["error"])
                        with me.cv: me.got[d["id"]]=d["snap"]; me.cv.notify_all()
                    r,mine,end=b"null",me.loads,time.time()+5
                    while mine==me.loads and time.time()<end:
                        try: r=json.dumps(me.q.get(timeout=.05)).encode(); break
                        except queue.Empty: pass
                try: s.send_response(200); s.send_header("Content-Length",str(len(r))); s.end_headers(); s.wfile.write(r)
                except OSError: pass
        self.srv=http.server.ThreadingHTTPServer(("127.0.0.1",0),H); threading.Thread(target=self.srv.serve_forever,daemon=True).start()
    def open(self,q):
        self.dir=tempfile.mkdtemp(prefix="sky-edge-")
        self.p=subprocess.Popen([os.environ.get("SKY_BROWSER") or apps.browser_exe("edge"),*(["--no-sandbox"] if os.name!="nt" else []),"--headless=new","--disable-background-timer-throttling","--disable-renderer-backgrounding","--disable-backgrounding-occluded-windows","--disable-features=CalculateNativeWinOcclusion,IntensiveWakeUpThrottling",f"--user-data-dir={self.dir}","--no-first-run","--window-size=1500,1000","--mute-audio",f"http://127.0.0.1:{self.srv.server_port}/x?p={q}"],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    def ask(self,do,**k):
        self.n+=1; i=self.n; self.q.put({"id":i,"do":do,**k}); end=time.time()+(90 if i==1 else 20)  # the browser starts slowly beside a model that has just been loaded
        with self.cv:
            while i not in self.got:
                if not self.cv.wait(max(.01,end-time.time())) and time.time()>end: raise RuntimeError("the hidden page does not answer")
            return self.got.pop(i)
    def go(self,where):
        """Another page. The old one asks for nothing more, and nothing is asked before the new one is there."""
        old=self.loads; self.n+=1; self.q.put({"id":self.n,"do":"go","t":where}); end=time.time()+20
        while self.loads==old and time.time()<end: time.sleep(.02)
    def close(self):
        self.p.terminate()
        if os.name=="nt": subprocess.run(["taskkill","/PID",str(self.p.pid),"/T","/F"],capture_output=True)
        self.srv.shutdown()
TOP=90; PROGRAM=re.compile(r" - Maple (Studio|Mail|Settings|Sheets|Photos|Calendar|Tunes|Meet|Files|Stock|Paint)$" if not os.environ.get("SKY_AS_PAGE") else r"(?!)")
# The window "Open" of Windows, which a page brings up for an upload. The real one is tested by real_upload.py.
PICK={"name":"","folder":"","all":False}
def dialog():
    here=pathlib.Path(PICK["folder"] or tempfile.gettempdir()); found=sorted(p.name for p in here.iterdir()) if here.is_dir() else []
    els=[screen.Element(i+1,"listitem",n,Rect(200,130+30*i,600,155+30*i)) for i,n in enumerate(found[:8])]
    els+=[screen.Element(20,"edit","File name:",Rect(200,500,600,525),value=PICK["name"],editable=True,focused=True,automation_id="1148"),screen.Element(21,"button","Open",Rect(620,500,700,525),automation_id="1"),screen.Element(22,"button","Cancel",Rect(710,500,790,525),automation_id="2")]
    o=screen.Observation(winapi.WindowInfo(W+1,"Open","#32770","msedge.exe",1),Rect(0,0,800,540),Rect(0,0,1280,900),els,"",None,[]); o._screenshot=Image.new("RGB",(800,540),"white"); return o
def picking(): return bool(PAGE and PAGE.ask("snap").get("pick"))
def dialog_key(k):
    if k=="ctrl+a": PICK["all"]=True
    if k=="enter": dialog_open()
    if k=="esc": PAGE.ask("give",t=[])
def dialog_open():
    said=PICK["name"].strip(); PICK["name"]=""
    if pathlib.Path(said).is_dir(): PICK["folder"]=said; return
    files=[pathlib.Path(PICK["folder"] or ".")/n.strip() for n in (re.findall(r'"([^"]+)"',said) or [said])]
    if all(f.is_file() for f in files): PAGE.ask("give",t=[f.name for f in files])
    else: PICK["name"]=said
def observe(all=False):
    d=PAGE.ask("snap",all=all); w,h=d["w"],d["h"];
    if d.get("pick"): return dialog()
    R=lambda r: Rect(r[0],r[1]+TOP,r[2],r[3]+TOP); els=[]; order=[]
    def add(kind,name,rect,**k): els.append(screen.Element(len(els)+1,kind,name,rect,**k))
    add("button","Back",Rect(5,10,40,40)); add("button","Refresh",Rect(45,10,80,40)); add("edit","Address and search bar",Rect(120,8,900,42),value=d["url"],editable=True); add("document",d["title"],Rect(0,TOP,w,h+TOP))
    for e in d["els"]:
        if e["off"]: continue
        add(e["kind"],e["name"],R(e["rect"]),value=e["value"],selected=e["sel"],editable=e["edit"],focused=e["focus"],password=e["password"]); order.append((e["n"],els[-1]))
    texts=[(R(t[0]),t[1]) for t in d["texts"]]; sight.label_boxes(els,texts)
    im=Image.new("RGB",(w,h+TOP),"white"); dr=ImageDraw.Draw(im)
    for t in d["texts"]:
        c=t[2]
        if c.startswith("rgb("): dr.rectangle([t[3][0],t[3][1]+TOP,t[3][2],t[3][3]+TOP],fill=tuple(int(x) for x in c[4:-1].split(",")))
    for r,data in d.get("canvas",[]): im.paste(Image.open(io.BytesIO(base64.b64decode(data.split(",")[1]))).convert("RGB").resize((r[2]-r[0],r[3]-r[1])),(r[0],r[1]+TOP))
    program=PROGRAM.search(d["title"])  # this page stands for a program of its own, without a browser around it
    if program: els[:]=[e for e in els if e.kind!="document" and e.rect.top>=TOP]
    o=screen.Observation(winapi.WindowInfo(W,d["title"],"Maple"+program[1],f"maple{program[1].lower()}.exe",1) if program else winapi.WindowInfo(W,d["title"]+" - Personal - Microsoft Edge","Chrome_WidgetWin_1","msedge.exe",1),Rect(0,0,w,h+TOP),Rect(0,0,w,h+TOP),els,"\n".join(t for _,t in texts),None,texts)
    if all: o.flow=[e for _,e in sorted([*order,*((t[4],screen.Element(-i,"text",t[1],R(t[0]))) for i,t in enumerate(d["texts"],1))],key=lambda x:x[0])]
    o.blocks=d.get("blocks",{}); o._screenshot=im; return o
def whole(hwnd):
    """The page with what is scrolled away, as screen.whole reads it on Windows."""
    if picking(): return None
    o=observe(True); page=next((e for e in o.elements if e.kind=="document"),None)
    if page is None: return None
    seen=page.rect; o.elements=[e for e in o.elements if e is not page and e.name not in ("Back","Refresh","Address and search bar")]; address=PAGE.ask("snap")["url"]
    rects=[e.rect for e in o.elements]+[r for r,_ in o.texts]; area=Rect(0,min([seen.top,*(r.top for r in rects)]),seen.right,max([seen.bottom,*(r.bottom for r in rects)]))
    o.elements.append(screen.Element(9999,"document",page.name,area,value=address)); o.window_rect=area; return o,seen
def wheel(x,y,notches,c,horizontal=False): PAGE.ask("scroll",t=100*notches)
def clicked(x,y,c,button="left",count=1,ready=None):
    if ready: ready()
    if not picking(): PAGE.ask("click",x=x,y=y-TOP)
    elif x>620 and x<700 and y>495: dialog_open()
inputs.click=clicked; am.Agent._glance=lambda s: s._observe()
FIRST=[]  # when the first thing was done on the page
BEGAN=[0.0]
def noted(do): return lambda *a,**k: (FIRST.append(time.time()),do(*a,**k))[1]
inputs.press=lambda k,c,repeat=1: [dialog_key(k) if picking() else PAGE.ask("key",t=k) for _ in range(repeat)]
def typed(t,c,soft_breaks=False,left=None):
    if picking(): PICK["name"]=t if PICK["all"] else PICK["name"]+t; PICK["all"]=False
    else: PAGE.ask("type",t=t)
    return len(t)
inputs.clipboard_text=lambda: PAGE.ask("snap")["clip"]; inputs.clipboard_count=lambda: PAGE.ask("snap")["copies"]; inputs.to_clipboard=lambda t: bool(PAGE.ask("clip",t=t)); inputs.kept_clipboard=contextlib.nullcontext
screen.hidden_inputs=lambda h: []; screen.cursor_in_box=lambda: PAGE.ask("snap")["inBox"]; screen.focus_left=lambda box: False
inputs.type_text=typed; inputs.enter_long_text=typed; inputs.move_to=lambda *a,**k: None; inputs.scroll=wheel; inputs.drag=refuse
screen.at=lambda x,y: []; screen.selected_text_length=lambda *a: 0; screen.out_of_view=lambda *a,**k: []; screen.whole_text=lambda *a,**k: ""; screen.observe=lambda h,*a,**k: observe(); screen.whole=whole
winapi.foreground_window=lambda: W; winapi.root_window=lambda h: W; winapi.app_windows=lambda *a,**k: [winapi.WindowInfo(W,"Practice - Microsoft Edge","Chrome_WidgetWin_1","msedge.exe",1)]
from skyagent import tables, workshop
MADE=pathlib.Path(tempfile.mkdtemp(prefix="sky-made-")); workshop.home=lambda: MADE; apps.open_file=lambda p: 0  # files are written there, and no program opens them
def made():
    """The newest table that was written."""
    return tables.read(max(MADE.glob("*.*"),key=lambda p:p.stat().st_mtime))
am.Graph=lambda path,keep=None: graph.Graph(None)  # what is practised is not remembered
LEFT=pathlib.Path(tempfile.mkdtemp(prefix="sky-left-"))/"unfinished.json"; _kept=am.unfinished.Unfinished; am.unfinished.Unfinished=lambda path,keep: _kept(LEFT,lambda: True)  # and what is left of a task not in data/
A=am.Agent; A._dialog_in_front=lambda s: picking(); A._window_there=lambda s,h: picking() if h==W+1 else True; A._observe=lambda s: observe(); A._ensure_target=lambda s: None; A._focus_target=lambda s: None; A._log=lambda *a,**k: None; A._focus_expected=lambda s: None; A._page_lines=lambda s,o: PAGE.ask("snap")["page"].split("\n")
def scroll(s,a,ctx,c):
    d=PAGE.ask("scroll",t=(100*a["amount"] if a.get("amount") else 600)*(-1 if a.get("direction")=="up" else 1)); return "scrolled "+a.get("direction","down")
A._do_scroll=scroll
def open_page(s,u,b,c):
    if u.startswith(media.SITES["youtube"][:-2]) and PAGE: return PAGE.go("/x?p=tunes&q="+u.split("=",1)[1]) or apps.OpenResult("Opened.",W)  # the practice page stands for the video site
    return apps.OpenResult("Opened.",W) if "mail" in (PAGE and observe().window.title.lower()) and u in skills.COMPOSE.values() else apps.open_url(u)  # the practice page stands for the user's mail program
A._open_page=open_page
if os.environ.get("SKY_TRACE"):  # what the task AI is shown and what it answers, one JSON object a line
    _decide=taskbrain.TaskBrain.decide
    def decide(self,messages,form,*a,**k):
        s=time.time(); r=_decide(self,messages,form,*a,**k)
        with open(os.environ["SKY_TRACE"],"a",encoding="utf-8") as f: f.write(json.dumps({"seconds":round(time.time()-s,1),"shown":messages[-1]["content"],"answer":r},ensure_ascii=False)+"\n")
        return r
    taskbrain.TaskBrain.decide=decide; _answer=getattr(taskbrain.TaskBrain,"answer",None)
    def answer(self,messages,*a,**k):
        s=time.time(); r=_answer(self,messages,*a,**k)
        with open(os.environ["SKY_TRACE"],"a",encoding="utf-8") as f: f.write(json.dumps({"seconds":round(time.time()-s,2),"shown":messages[-1]["content"],"answer":r,"model":self.last.split("/")[-1][:24]},ensure_ascii=False)+"\n")
        return r
    taskbrain.TaskBrain.answer=answer
from web import stand_in
SEARCHED,NOTED=stand_in()  # the web and Notepad of the practice: a few pages of our own, and a list
_whole=screen.web_page
def whole_page(hwnd,limit=0):  # as in a real browser: all of its text, also of buttons and of what is out of view
    if found:=_whole(hwnd,limit): return found
    d=PAGE.ask("snap") if PAGE else None
    return screen.WebPage(d["title"],d["page"],None) if d and not d.get("pick") and not PROGRAM.search(d["title"]) else None
screen.web_page=whole_page
from skyagent import filepick
SHOTS=pathlib.Path(tempfile.mkdtemp(prefix="sky-shots-"))/"Screenshots"; SHOTS.mkdir()
for i,n in enumerate(("Screenshot (4).png","Screenshot (9).png","Screenshot (2).png","Screenshot (7).png","Screenshot (5).png")):  # newest first is 5, 7, 2, 9, 4: neither by name nor by number
    (SHOTS/n).write_bytes(b"x"); os.utime(SHOTS/n,(1_790_000_000+i*3600,)*2)
filepick.screenshots=lambda: SHOTS
MARKED=[]
SAID=[]  # what was said aloud in the middle of the work
def job(html,q,text,answers=(),yes=False,limit=110,show=True,meanwhile=None):
    """Run one task on one page, or several sentences one after the other; (what the page noticed, the result, seconds, questions, confirmations, tried to open)."""
    global PAGE
    PICK.update(name="",folder="",all=False); PAGE=Page(html); PAGE.open(q); ANS=list(answers); asked=[]; conf=[]; opened=[]
    class Host:
        def __getattr__(s,n): return lambda *a,**k: None
        def status(s,x,st="working"): print("     .",x[:200].replace("\n"," "),flush=True) if show and not x.endswith("thinking…") else None
        def confirm(s,d,l,c): conf.append(d); print("   CONFIRM ->",yes,":",d[:200],flush=True) if show else None; return yes
        def ask(s,x):
            fits=next((i for i,w in enumerate(ANS) if isinstance(w,str) or re.search(w[0],x,re.I)),None); a=ANS.pop(fits) if fits is not None else None; a=a if a is None or isinstance(a,str) else a[1]  # (words of the question, the answer)
            asked.append((x,a)); print("   ASKED:",x.replace(chr(10)," / ")[:200],"->",a,flush=True) if show else None; return a
        def own_window(s,h): return False
        def say(s,x,*k): SAID.append(x); print("   SAYS:",x[:200],flush=True) if show else None
        def draw(s,shapes,*k):
            """A pupil who clicks what is marked, a moment later."""
            MARKED[:]=[x.text for x in shapes]; r=shapes[0].rect
            if "teach" in str(text): threading.Timer(1.5,lambda: PAGE.ask("click",x=(r.left+r.right)//2,y=(r.top+r.bottom)//2-TOP)).start()
        def target_window(s): return W
    def no(w): opened.append(w); print("   (would open",w,")",flush=True) if show else None; return apps.OpenResult("Opened.",W)
    apps.open_app=lambda i,n,w=False: no(n); apps.open_place=lambda p,*k: no(p.name); apps.open_url=lambda u,b=None,**k: no(u); A._open_browser=lambda s,k,n,c: no(k).message if hasattr(no(k),"message") else "opened"
    try:
        for _ in range(40):
            try:
                if observe().window.title!="Practice - Microsoft Edge" and "Loading" not in observe().window.title: break
                time.sleep(.1)
            except RuntimeError: time.sleep(.2)
        a=A(config.Settings.load(),Host()); a.settings.local_model=os.environ.get("SKY_MODEL") or a.settings.local_model
        if ONLINE: go_online(a.settings)
        a.mind.save=lambda: None; config.Settings.save=lambda s: None; c=Control(); t=threading.Timer(limit*SLOW,c.stop); t.daemon=True; t.start()
        s=time.time(); BEGAN[:]=[s]; FIRST.clear(); inputs.click,inputs.press,inputs.type_text=[f if getattr(f,"noted",0) else noted(f) for f in (inputs.click,inputs.press,inputs.type_text)]
        for f in (inputs.click,inputs.press,inputs.type_text): f.noted=1
        SAID.clear()
        if meanwhile:  # as in the app (ui._router): what is said while a sentence is carried out goes to the work, and what comes too late is the next sentence
            def talk():
                while time.time()-s<.3 if meanwhile[0]=="at once" else not FIRST: time.sleep(.02)
                c.tell(meanwhile[1])
            threading.Thread(target=talk,daemon=True).start()
        if callable(text): r=text(a,c)  # a voice (aloud.py)
        for said in [text] if isinstance(text,str) else () if callable(text) else text:
            if not isinstance(text,str): print("   SAID:",said,flush=True)
            r=a.run(a.heard([said]).text,c,mode="drive",spoken=True)
            if not isinstance(text,str): print("   ->",r.success,r.summary[:300].replace("\n"," / "),f"({time.time()-s:.0f}s)",flush=True)
        for later in c.take_messages(): SAID.append(r.summary); r=a.run(a.heard([later]).text,c,mode="drive",spoken=True)
        dt=time.time()-s; FIRST[:]=[x-s for x in FIRST[:1]]; t.cancel(); time.sleep(.2)
        return PAGE.state.get("log",[]),r,dt,asked,conf,opened
    finally: PAGE.close()
