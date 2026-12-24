"""The first window: which AI thinks for Sky? "Run on open source model" or "Add API key". Also in the menu, to change it."""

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

OFFERED = {  # what the button "Add API key" offers, by the name of the service in taskbrain.SERVICES
    "claude": "Claude", "openai": "ChatGPT", "grok": "Grok", "nvidia": "Nemotron 3.5 Super (NVIDIA)",
}  # fmt: skip


class StartDialog:
    def __init__(self, app: App) -> None:
        self.app = app
        self.size = (0, 0)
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
        self.open_button = self._button("Run on open source model", self.laptop)
        self._words("Free and private: Qwen runs on this laptop, and what is on your screen stays here. It needs a large download once. "
                    "Without a good graphics card it is slow: a longer task takes several minutes.")
        self.key_button = self._button("Add API key", self.key)
        self._words("Claude, ChatGPT, Grok or Nemotron. Much faster on most laptops. While a longer task runs, the text on your screen goes to the company you choose, "
                    "and most of them charge you for it.")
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
        self.service = tk.StringVar(value=s.task_service if s.task_service in OFFERED else "claude")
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
        ttk.Label(self.page, text="Model").pack(anchor="w")
        self.which = ttk.Combobox(self.page, state="readonly")
        self.which.pack(fill="x", pady=(px(2), px(8)))
        self.sent = self._words("")
        self.go = self._button("Test and use it", self.use_key)
        self.result = self._words("")
        bottom = ttk.Frame(self.page)
        bottom.pack(fill="x")
        ttk.Button(bottom, text="Back", command=self.first).pack(side="left")
        self.anyway = ttk.Button(bottom, text="Save without a test", command=lambda: self._keep(self._chosen()))
        self.entry.bind("<Return>", lambda _: self.use_key())
        self._other_service()
        self.entry.focus_set()

    def _other_service(self) -> None:
        name = self.service.get()
        service, s = providers.PROVIDERS[name], self.app.settings
        self.where.configure(text=f"Get a key: {service.key_page.removeprefix('https://')}")
        self.where.bind("<Button-1>", lambda _: webbrowser.open(service.key_page))
        self.entry.delete(0, "end")
        self.entry.insert(0, getattr(s, f"{name}_api_key"))
        self.which.configure(values=list(service.models))
        self.which.set(s.task_model if s.task_model in service.models else service.models[0])
        self.sent.configure(text=f"{service.terms}\nDuring longer tasks and when you talk with me, your words, the text on your screen and what I remember about you go to {taskbrain.place(name)}. "
                                 "Your voice does not. The key is locked to your Windows account and goes only there.")
        self.result.configure(text="")
        self.anyway.pack_forget()

    def _paste(self) -> None:
        try:
            text = self.window.clipboard_get()
        except tk.TclError:
            return
        self.entry.delete(0, "end")
        self.entry.insert(0, "".join(text.split())[:400])

    def _chosen(self) -> dict[str, object]:
        name = self.service.get()
        return {"task_ai": "online", "task_service": name, "task_model": self.which.get(), f"{name}_api_key": "".join(self.entry.get().split()), "chosen": True}

    def use_key(self) -> None:
        new = self._chosen()
        if not new[f"{new['task_service']}_api_key"]:
            self.tell("Please paste your key first.", bad=True)
            return
        self.go.configure(state="disabled")
        self.result.configure(text="Testing the key…", foreground="#555")
        settings = replace(self.app.settings, **new)  # type: ignore[arg-type]

        def work() -> None:
            line = "\n".join(taskbrain.check(settings)) or "✗ no answer"
            self.app.ui_queue.put(functools.partial(self._tested, new, line))

        threading.Thread(target=work, name="sky-test-key", daemon=True).start()

    def _tested(self, new: dict[str, object], line: str) -> None:
        if not self.window.winfo_exists() or not self.go.winfo_exists():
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
