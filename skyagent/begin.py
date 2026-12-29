"""The first window: which AI thinks for Sky? "Add API key" (recommended, NVIDIA first) or "Run on open source model". Also in the menu, to change it."""

from __future__ import annotations

import functools
import threading
import tkinter as tk
import webbrowser
from collections.abc import Callable
from dataclasses import replace
from tkinter import ttk
from typing import TYPE_CHECKING

from . import ears, localai, product, providers, taskbrain

if TYPE_CHECKING:
    from .ui import App

OFFERED = {  # what the button "Add API key" offers, by the name of the service in taskbrain.SERVICES; the first one is recommended
    "nvidia": "Nemotron, NVIDIA (recommended)", "claude": "Claude", "openai": "ChatGPT", "grok": "Grok",
}  # fmt: skip


class StartDialog:
    def __init__(self, app: App) -> None:
        self.app = app
        self.size = (0, 0)
        self.typed: dict[str, str] = {}  # the keys, while this window is open
        window = self.window = tk.Toplevel(app.root)
        window.title(f"{product.NAME}: which AI?")
        window.attributes("-topmost", True)
        window.resizable(False, False)
        window.configure(padx=app.px(20), pady=app.px(16))
        window.bind("<Escape>", lambda _: window.destroy())
        self.wide = app.px(470)
        self.page = ttk.Frame(window)
        self.page.pack(fill="both", expand=True)
        self.first()
        window.bind("<Configure>", self._stay_on_screen)
        self._stay_on_screen()

    def _stay_on_screen(self, _: object = None) -> None:
        """In the middle, below Sky's own symbol and speech bubble, and never lower than the screen; the pages differ in height."""
        size = (self.window.winfo_reqwidth(), self.window.winfo_reqheight())
        if size == self.size or size[1] < 50:
            return
        self.size = size
        low = self.window.winfo_screenheight() - size[1] - self.app.px(90)  # its title and the taskbar
        self.window.geometry(f"+{(self.window.winfo_screenwidth() - size[0]) // 2}+{max(10, min(self.app.px(215), low))}")

    # -------------------------------------------------------------------- parts

    def _clear(self, title: str) -> None:
        for old in self.page.winfo_children():
            old.destroy()
        ttk.Label(self.page, text=title, font=("Segoe UI Semibold", 15)).pack(anchor="w", pady=(0, self.app.px(8)))

    def _words(self, text: str, link: str = "", colour: str = "#555") -> ttk.Label:
        label = ttk.Label(self.page, text=text, wraplength=self.wide, justify="left", foreground="#0b57d0" if link else colour)
        label.pack(anchor="w", pady=(0, self.app.px(8)))
        if link:
            label.configure(cursor="hand2")
            label.bind("<Button-1>", lambda _: webbrowser.open(link))
        return label

    def _button(self, text: str, action: Callable[[], object]) -> tk.Button:
        button = tk.Button(self.page, text=text, command=action, font=("Segoe UI Semibold", 12), bg="#2f6fed", fg="white", activebackground="#2559c4",
                           activeforeground="white", relief="flat", cursor="hand2", pady=self.app.px(7))
        button.pack(fill="x", pady=(self.app.px(6), self.app.px(4)))
        return button

    # -------------------------------------------------------------------- pages

    def first(self) -> None:
        self._clear("Which AI shall think for me?")
        self._words("Simple commands such as “open Chrome” work at once with either. For longer tasks, such as finding a bus, I need one of these:")
        self.key_button = self._button("Add API key (recommended)", self.key)
        self._words("A big model, best NVIDIA’s Nemotron; or Claude, ChatGPT or Grok. Faster and better at longer tasks. When you say something in your own words, and while a task runs, the text on your screen "
                    "goes to the company you choose, and most of them charge you for it.")
        self.open_button = self._button("Run on open source model", self.laptop)
        self._words("The backup, free and private: Qwen runs on this laptop, and what is on your screen stays here. It needs a large download once. "
                    "Without a good graphics card it is slow: a longer task takes several minutes.")
        self._words("You can change this at any time: ⋯ → Choose the AI.")

    def laptop(self) -> None:
        self._clear("Open source model on this laptop")
        here = taskbrain.on_this_pc(fresh=True)
        memory = ears.memory_gb()
        self.model = here[0] if here else localai.fitting(memory)
        if here:
            self._words(f"{self.model} is on this laptop already. Nothing has to be downloaded.")
        elif not self.model:
            self._words(f"This laptop has {memory:.0f} GB of memory. A model that is good enough for longer tasks needs 8 GB or more, so I advise an API key here.")
            self._button("Add API key", self.key)
            ttk.Button(self.page, text="Back", command=self.first).pack(anchor="w")
            return
        else:
            size = localai.gigabytes(self.model) + (0 if localai.program() else localai.SIZE / 1e9)
            self._words(
                f"I will now get, only once ({size:.0f} GB):\n"
                + ("" if localai.program() else "•  Ollama, the free program that runs the model (ollama.com). I install it for you.\n")
                + f"•  {self.model}, an open-source model that fits the {memory:.0f} GB of memory here.\n\n"
                "You can go on working meanwhile. If the internet is lost, or you quit, I go on later where I stopped."
            )
        self.go = self._button("Use it" if here else "Download and use it", self.use_laptop)
        self.result = self._words("")
        ttk.Button(self.page, text="Back", command=self.first).pack(anchor="w")

    def use_laptop(self) -> None:
        s = self.app.settings
        s.task_ai, s.local_model, s.chosen, s.setting_up = "laptop", self.model, True, self.model
        s.save()
        self.go.configure(state="disabled")
        self.app.set_up_local_ai(self.tell)

    def tell(self, text: str, bad: bool = False) -> None:
        """From the work in the background; the window may be closed by now."""
        if self.window.winfo_exists() and self.result.winfo_exists():
            self.result.configure(text=text, foreground="#c2334d" if bad else "#1a7f37" if text.startswith("✓") else "#555")
            if bad and self.go.winfo_exists():
                self.go.configure(state="normal")

    def key(self) -> None:
        self._clear("Add an API key")
        px, s = self.app.px, self.app.settings
        if not hasattr(self, "service"):
            self.service = tk.StringVar(value=s.task_service if s.task_service in OFFERED else next(iter(OFFERED)))
        choices = ttk.Frame(self.page)
        choices.pack(fill="x", pady=(0, px(8)))
        for i, (name, title) in enumerate(OFFERED.items()):
            ttk.Radiobutton(choices, text=title, value=name, variable=self.service, command=self._other_service).grid(row=i // 2, column=i % 2, sticky="w", padx=(0, px(20)), pady=px(2))
        self.where = self._words(" ", "x")
        ttk.Label(self.page, text="Paste your key here").pack(anchor="w")
        line = ttk.Frame(self.page)
        line.pack(fill="x", pady=(px(2), px(8)))
        self.entry = ttk.Entry(line, show="•")
        self.entry.pack(side="left", fill="x", expand=True)
        ttk.Button(line, text="Paste", command=self._paste).pack(side="left", padx=(px(6), 0))
        self.sent = self._words("")
        self.go = self._button("Next: choose the model", self.ask_models)
        self.result = self._words("")
        bottom = ttk.Frame(self.page)
        bottom.pack(fill="x")
        ttk.Button(bottom, text="Back", command=self.first).pack(side="left")
        self.anyway = ttk.Button(bottom, text="Go on without asking", command=lambda: self.models([], "line"))
        self.entry.bind("<Return>", lambda _: self.ask_models())
        self._other_service()
        self.entry.focus_set()

    def _other_service(self) -> None:
        name = self.service.get()
        service = providers.PROVIDERS[name]
        self.where.configure(text=f"Get a key: {service.key_page.removeprefix('https://')}")
        self.where.bind("<Button-1>", lambda _: webbrowser.open(service.key_page))
        self.entry.delete(0, "end")
        self.entry.insert(0, self.typed.get(name) or getattr(self.app.settings, f"{name}_api_key"))
        self.sent.configure(text=f"{service.terms}\nDuring longer tasks and when you talk with me (also while you are still speaking), your words, the text on your screen and what I remember about you go to {taskbrain.place(name)}. "
                                 "Your voice does not. The key is locked to your Windows account and goes only there.")
        self.result.configure(text="")
        self.anyway.pack_forget()

    def ask_models(self) -> None:
        """Is the key right, and which models does it open?"""
        name, key = self.service.get(), "".join(self.entry.get().split())
        if not key:
            self.tell("Please paste your key first.", bad=True)
            return
        if not key.isascii() or not key.isprintable():
            self.tell("This is not a key: it has letters in it that no key has. Please copy it once more.", bad=True)
            return
        self.typed[name] = key
        self.go.configure(state="disabled")
        self.result.configure(text=f"Asking {taskbrain.place(name)} for its models…", foreground="#555")

        def work() -> None:
            names, fault = taskbrain.TaskBrain("", True, key, name).look()
            self.app.ui_queue.put(functools.partial(self._answered, name, names, fault))

        threading.Thread(target=work, name="sky-models", daemon=True).start()

    def _answered(self, name: str, names: list[str], fault: str) -> None:
        if not self.window.winfo_exists() or not self.go.winfo_exists() or self.go.cget("text") != "Next: choose the model":
            return
        if name != self.service.get():  # another one was chosen meanwhile
            self.go.configure(state="normal")
            return
        if fault == "key":
            self.tell(f"{taskbrain.place(name)} did not accept this key. Is all of it there, and is it a key for {OFFERED[name].removesuffix(" (recommended)")}?", bad=True)
        elif fault == "line":
            self.tell(f"I cannot reach {taskbrain.place(name)}. Is this laptop online?", bad=True)
            self.anyway.pack(side="right")
        else:
            self.models(names, fault)

    def models(self, names: list[str], fault: str = "") -> None:
        """The second page of a key: which model? One from the list, or any other by its name."""
        name, px, s = self.service.get(), self.app.px, self.app.settings
        self.there, self.fault = names, fault
        self._clear("Choose the model")
        at = taskbrain.place(name)
        self._words(f"{at} offers {len(names)} models for this key. “Automatic” is a good choice: it takes the best one I know, and another one if that is gone or too busy." if names else
                    f"{at} did not tell me its models, so these are the ones I know. “Automatic” is a good choice.")
        self.search = tk.StringVar()
        if len(names) > 12:
            line = ttk.Frame(self.page)
            line.pack(fill="x", pady=(0, px(4)))
            ttk.Label(line, text="Search").pack(side="left", padx=(0, px(6)))
            ttk.Entry(line, textvariable=self.search).pack(side="left", fill="x", expand=True)
            self.search.trace_add("write", lambda *_: self._fill())
        frame = ttk.Frame(self.page)
        frame.pack(fill="x", pady=(0, px(8)))
        self.which = tk.Listbox(frame, height=8, exportselection=False, activestyle="none", font=("Segoe UI", 10), relief="solid", borderwidth=1, highlightthickness=0, selectbackground="#2f6fed", selectforeground="white")
        bar = ttk.Scrollbar(frame, command=self.which.yview)
        self.which.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.which.pack(side="left", fill="x", expand=True)
        self.which.bind("<<ListboxSelect>>", lambda _: self._picked())
        self.which.bind("<Double-Button-1>", lambda _: self.use_key())
        ttk.Label(self.page, text="Not in the list? Type the name of any model and press Add").pack(anchor="w")
        line = ttk.Frame(self.page)
        line.pack(fill="x", pady=(px(2), px(8)))
        self.custom = ttk.Entry(line)
        self.custom.pack(side="left", fill="x", expand=True)
        self.custom.bind("<Return>", lambda _: self.add_model())
        ttk.Button(line, text="Add", command=self.add_model).pack(side="left", padx=(px(6), 0))
        self.take_away = ttk.Button(line, text="Remove", command=self.remove_model, state="disabled")
        self.take_away.pack(side="left", padx=(px(6), 0))
        self.go = self._button("Test and use it", self.use_key)
        self.result = self._words("")
        bottom = ttk.Frame(self.page)
        bottom.pack(fill="x")
        ttk.Button(bottom, text="Back", command=self.key).pack(side="left")
        self.anyway = ttk.Button(bottom, text="Save without a test", command=lambda: self._keep(self._chosen()))
        self.model_name = s.task_model if s.task_service == name else ""
        self._fill()

    def _fill(self) -> None:
        """The list: automatic, those the user added, those I know, and all others the service has."""
        name = self.service.get()
        own, known = self.app.settings.own_models(name), providers.PROVIDERS[name].models
        rest = [m for m in dict.fromkeys((*(k for k in known if k in self.there or not self.there), *self.there)) if m not in own]
        best = next((k for k in known if k in self.there), known[0])
        wanted = self.search.get().lower().split()
        rows = [("", f"Automatic: {best}"), *((m, f"{m}   (added by you)") for m in own), *((m, m) for m in rest)]
        self.rows = [r for r in rows if not r[0] or all(w in r[0].lower() for w in wanted)]
        self.which.delete(0, "end")
        for _, shown in self.rows:
            self.which.insert("end", shown)
        self._select(self.model_name if any(m == self.model_name for m, _ in self.rows) else "")

    def _select(self, model: str) -> None:
        at = next(i for i, (m, _) in enumerate(self.rows) if m == model)
        self.which.selection_clear(0, "end")
        self.which.selection_set(at)
        self.which.see(at)
        self._picked()

    def _picked(self) -> None:
        if at := self.which.curselection():  # type: ignore[no-untyped-call]
            self.model_name = self.rows[at[0]][0]
        self.take_away.configure(state="normal" if self.model_name in self.app.settings.own_models(self.service.get()) else "disabled")

    def add_model(self) -> bool:
        """The typed name goes into the list and is chosen. It is kept, also for the next time."""
        model, name, s = taskbrain.model_name(self.custom.get()), self.service.get(), self.app.settings
        if not model:
            self.tell("Please type the name exactly as the service writes it, without spaces, for example claude-opus-5-6.", bad=True)
            return False
        if model not in s.own_models(name) and model not in self.there:
            s.custom_models = {**s.custom_models, name: [model, *s.own_models(name)][:30]}
            s.save()
        self.custom.delete(0, "end")
        self.search.set("")
        self.model_name = model
        self._fill()
        self.tell("Added. Press “Test and use it” to see whether it works.")
        return True

    def remove_model(self) -> None:
        name, s = self.service.get(), self.app.settings
        s.custom_models = {**s.custom_models, name: [m for m in s.own_models(name) if m != self.model_name]}
        if s.task_service == name and s.task_model == self.model_name:
            s.task_model = ""
        s.save()
        self.model_name = ""
        self._fill()

    def _paste(self) -> None:
        try:
            text = self.window.clipboard_get()
        except tk.TclError:
            return
        self.entry.delete(0, "end")
        self.entry.insert(0, "".join(text.split())[:400])

    def _chosen(self) -> dict[str, object]:
        name = self.service.get()
        return {"task_ai": "online", "task_service": name, "task_model": self.model_name, f"{name}_api_key": self.typed.get(name, ""), "chosen": True}

    def use_key(self) -> None:
        if self.custom.get().strip() and not self.add_model():  # typed, but "Add" was not pressed
            return
        new = self._chosen()
        self.go.configure(state="disabled")
        self.result.configure(text="Testing it with one small question…", foreground="#555")
        settings = replace(self.app.settings, **new)  # type: ignore[arg-type]

        def work() -> None:
            line = "\n".join(taskbrain.check(settings)) or "✗ no answer"
            self.app.ui_queue.put(functools.partial(self._tested, new, line))

        threading.Thread(target=work, name="sky-test-key", daemon=True).start()

    def _tested(self, new: dict[str, object], line: str) -> None:
        if not self.window.winfo_exists() or not self.go.winfo_exists() or self.go.cget("text") != "Test and use it":
            return
        if line.startswith("✓"):
            self._keep(new)
            return
        self.tell(line.removeprefix("✗ ").removeprefix("Longer tasks: "), bad=True)
        self.anyway.pack(side="right")

    def _keep(self, new: dict[str, object]) -> None:
        s = self.app.settings
        for name, value in new.items():
            setattr(s, name, value)
        s.setting_up = ""
        s.save()
        self.window.destroy()
        self.app.write(f"✓ {taskbrain.about(s)} Say, for example, “find buses from Mysore to Bangalore tomorrow”.")
