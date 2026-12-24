"""Opens the settings window with the standard settings, tries every choice on the page "Tasks" and saves a picture of each page.
python practice/look_settings.py <folder>   (nothing is saved and no key or AI is used)"""
import sys,pathlib,queue,types
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent.parent))
import tkinter as tk
from tkinter import ttk
from skyagent import begin,dialogs,localai,screen,taskbrain,updates,winapi
from skyagent.config import Settings
OUT=pathlib.Path(sys.argv[1]); OUT.mkdir(parents=True,exist_ok=True)
Settings.save=lambda s: None
root=tk.Tk(); root.withdraw(); scale=root.winfo_fpixels("1i")/96
faults=[]
def under(w): return [w]+[x for c in w.winfo_children() for x in under(c)]
for models in ([],["qwen3.5:9b","qwen3.5:4b"]):
    taskbrain.on_this_pc=lambda fresh=False,m=models: m
    app=types.SimpleNamespace(root=root,px=lambda n: round(n*scale),settings=Settings(),agent=None,ui_queue=queue.Queue(),look_for_update=lambda: None)
    d=dialogs.SettingsDialog(app); w=d.window; w.geometry("+60+20"); w.update(); tabs=next(x for x in under(w) if isinstance(x,ttk.Notebook))
    for i in range(tabs.index("end")):
        title=tabs.tab(i,"text")
        if models and title!="Tasks": continue
        tabs.select(i); w.update(); w.after(300,w.quit); w.mainloop()
        high=w.winfo_rooty()+w.winfo_height()
        if high>w.winfo_screenheight() or w.winfo_reqwidth()>w.winfo_width()+2: faults.append(f"{title}: does not fit on the screen ({w.winfo_width()}x{w.winfo_height()})")
        for x in under(w):  # nothing may be cut off, or shown smaller than its words need
            if not x.winfo_viewable() or x.winfo_class() not in ("TLabel","TButton","TCheckbutton","TRadiobutton","Label","Button","Checkbutton","Radiobutton"): continue
            right,low=x.winfo_rootx()+x.winfo_width(),x.winfo_rooty()+x.winfo_height()
            if x.winfo_reqwidth()>x.winfo_width()+2 or x.winfo_reqheight()>x.winfo_height()+2 or right>w.winfo_rootx()+w.winfo_width()+1 or low>high+1:
                faults.append(f"{title}: cut off: {str(x.cget('text'))[:60]!r}")
        screen.grab(winapi.Rect(w.winfo_rootx()-8,w.winfo_rooty()-34,w.winfo_rootx()+w.winfo_width()+8,high+8)).save(OUT/f"{title}{'-with-Ollama' if models else ''}.png")
    page=w.nametowidget(tabs.tabs()[[tabs.tab(i,"text") for i in range(tabs.index("end"))].index("Tasks")]); tabs.select(page)
    for service in taskbrain.SERVICES:  # only the key box of the chosen service is there, and the page still fits
        d.vars["task_service"].set(service); w.update(); shown=[x for x in under(page) if x.winfo_class()=="TEntry" and x.winfo_viewable() and x.cget("show")]
        if len(shown)!=1 or d._values().task_service!=service: faults.append(f"{service}: {len(shown)} key boxes")
        if w.winfo_rooty()+w.winfo_height()>w.winfo_screenheight(): faults.append(f"Tasks with {service}: does not fit on the screen ({w.winfo_width()}x{w.winfo_height()})")
        if service=="own" and models: screen.grab(winapi.Rect(w.winfo_rootx()-8,w.winfo_rooty()-34,w.winfo_rootx()+w.winfo_width()+8,w.winfo_rooty()+w.winfo_height()+8)).save(OUT/"Tasks-own-service.png")
    d.vars["task_service"].set("nvidia"); w.update()
    for choice in taskbrain.CHOICES:
        d.vars["task_ai"].set(choice); got=d._values()
        if got.task_ai!=choice: faults.append(f"{choice} is not taken over")
        print(choice,"->",taskbrain.about(got))
    if models:
        d.vars["local_model"].set("qwen3.5:4b"); print("chosen model ->",taskbrain.about(Settings(task_ai="laptop",local_model=d._values().local_model)))
    w.destroy()
def look(d,name):  # one page of the first window
    w=d.window; w.geometry("+60+20"); w.update(); w.after(250,w.quit); w.mainloop(); high=w.winfo_rooty()+w.winfo_height()
    if high>w.winfo_screenheight() or w.winfo_rootx()+w.winfo_width()>w.winfo_screenwidth(): faults.append(f"{name}: does not fit on the screen ({w.winfo_width()}x{w.winfo_height()})")
    for x in under(w):
        if x.winfo_viewable() and x.winfo_class() in ("TLabel","TButton","Button","TRadiobutton") and (x.winfo_reqwidth()>x.winfo_width()+2 or x.winfo_reqheight()>x.winfo_height()+2 or x.winfo_rooty()+x.winfo_height()>high+1): faults.append(f"{name}: cut off: {str(x.cget('text'))[:60]!r}")
    screen.grab(winapi.Rect(w.winfo_rootx()-8,w.winfo_rooty()-34,w.winfo_rootx()+w.winfo_width()+8,high+8)).save(OUT/f"{name}.png")
said=[]; app=types.SimpleNamespace(root=root,px=lambda n: round(n*scale),settings=Settings(),ui_queue=queue.Queue(),write=lambda t,*_: said.append(t),set_up_local_ai=lambda tell: said.append("set up"))
localai.program=lambda: ""; d=begin.StartDialog(app); look(d,"Start-1-two-buttons")
for memory,models,name in ((16,[],"Start-2-download"),(6,[],"Start-3-small-laptop"),(16,["qwen3.5:9b"],"Start-4-model-is-there")):
    begin.ears.memory_gb=lambda m=memory: m; taskbrain.on_this_pc=lambda fresh=False,m=models: m
    d.first(); d.open_button.invoke(); look(d,name)
d.go.invoke()
if (app.settings.task_ai,app.settings.local_model,app.settings.chosen,said)!=("laptop","qwen3.5:9b",True,["set up"]): faults.append("the open source model is not taken over")
d.first(); d.key_button.invoke()
for service in begin.OFFERED:
    d.service.set(service); d._other_service(); look(d,f"Start-5-{service}")
class Asked:  # the service's own list, without asking one
    answer=([],"list")
    def __init__(self,*a,**k): pass
    def look(self): return Asked.answer
real,taskbrain.TaskBrain=taskbrain.TaskBrain,Asked
def ask(answer,name):
    Asked.answer=answer; d.key(); d.service.set("openai"); d._other_service(); d.entry.delete(0,"end"); d.entry.insert(0,"test-key"); d.ask_models(); app.ui_queue.get(timeout=5)(); look(d,name)
def rows(): return list(d.which.get(0,"end"))
def want(good,what): faults.append(what) if not good else None
ask(([],"key"),"Start-6-wrong-key"); want(d.go.cget("text").startswith("Next"),"a wrong key leads to the models")
ask(([],"line"),"Start-6-no-internet"); want(d.anyway.winfo_viewable(),"no way on without internet")
ask(([],"list"),"Start-7-no-list"); want(rows()[0].startswith("Automatic") and len(rows())>3,f"no list: {rows()}")
ask((["gpt-6.2-sol","gpt-9-maple",*(f"gpt-old-{i}" for i in range(30))],""),"Start-7-models"); want("gpt-9-maple" in rows() and len(rows())==33,f"models: {rows()}")
d.search.set("maple"); want(rows()==["Automatic: gpt-6.2-sol","gpt-9-maple"],f"search: {rows()}"); d.search.set("")
d.custom.insert(0,"two words"); d.add_model(); want(not app.settings.own_models("openai"),"a name with a space was taken"); d.custom.delete(0,"end")
d.custom.insert(0,'model="my-own-model"'); d.add_model(); look(d,"Start-8-own-model"); want(d._chosen()["task_model"]=="my-own-model" and rows()[1].startswith("my-own-model"),f"own model: {rows()}")
d.remove_model(); want(not app.settings.own_models("openai") and d.model_name=="","an own model cannot be removed")
d.custom.insert(0,"my-own-model"); taskbrain.TaskBrain=real  # typed, and "Test" pressed without "Add"
taskbrain.check=lambda s: ["✗ Longer tasks: ChatGPT has no model “my-own-model” that I can use with your key. Is the name spelled right? You can choose another one: ⋯ → Choose the AI."]
d.use_key(); app.ui_queue.get(timeout=5)(); look(d,"Start-9-wrong-model")
if app.settings.task_ai!="laptop": faults.append("a key that does not work was kept")
taskbrain.check=lambda s: ["✓ works"]; d.use_key(); app.ui_queue.get(timeout=5)()
if (app.settings.task_ai,app.settings.task_service,app.settings.openai_api_key,app.settings.task_model,app.settings.own_models("openai"))!=("online","openai","test-key","my-own-model",["my-own-model"]): faults.append("the key is not taken over")
app.get_update=lambda found,progress: (progress(40),False)[1]; app.update_wanted=False
u=dialogs.UpdateDialog(app,updates.Update("9.9.9",notes="- Maple Leaf opens faster\n- A new page for updates",size=90_000_000)); look(u,"Update-1"); u.start(); app.ui_queue.get(timeout=5)(); app.ui_queue.get(timeout=5)(); look(u,"Update-2-no-internet")
if str(u.go.cget("state"))!="normal" or app.update_wanted: faults.append("no second try after a failed download")
print("faults:",faults or "none"); sys.exit(bool(faults))
