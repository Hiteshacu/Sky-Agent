"""Opens the settings window with the standard settings, tries every choice on the page "Tasks" and saves a picture of each page.
python practice/look_settings.py <folder>   (nothing is saved and no key or AI is used)"""
import sys,pathlib,queue,types
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent.parent))
import tkinter as tk
from tkinter import ttk
from skyagent import dialogs,screen,taskbrain,winapi
from skyagent.config import Settings
OUT=pathlib.Path(sys.argv[1]); OUT.mkdir(parents=True,exist_ok=True)
Settings.save=lambda s: None
root=tk.Tk(); root.withdraw(); scale=root.winfo_fpixels("1i")/96
faults=[]
def under(w): return [w]+[x for c in w.winfo_children() for x in under(c)]
for models in ([],["qwen3.5:9b","qwen3.5:4b"]):
    taskbrain.on_this_pc=lambda fresh=False,m=models: m
    app=types.SimpleNamespace(root=root,px=lambda n: round(n*scale),settings=Settings(),agent=None,ui_queue=queue.Queue())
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
print("faults:",faults or "none"); sys.exit(bool(faults))
