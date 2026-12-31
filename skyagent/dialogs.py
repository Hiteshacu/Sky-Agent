"""The settings window and the welcome window of the first start."""

from __future__ import annotations

import functools
import threading
import time
import tkinter as tk
import webbrowser
from collections.abc import Callable
from dataclasses import fields, replace
from tkinter import messagebox, ttk
from typing import TYPE_CHECKING, Any

from . import account, apps, bench, brain, ears, inputs, modes, names, product, providers, taskbrain, updates
from .config import DATA_DIR, Settings, clear_history, keys_on_this_pc
from .drawing import COLORS
from .groq import check_services
from .store import Notes

if TYPE_CHECKING:
    from .ui import App


class SettingsDialog:
    def __init__(self, app: App) -> None:
        self.app = app
        s = app.settings
        window = tk.Toplevel(app.root)
        window.title(f"{product.NAME} settings")
        window.attributes("-topmost", True)
        window.configure(padx=app.px(12), pady=app.px(10))
        self.window = window
        self.vars: dict[str, tk.Variable] = {}
        tabs = ttk.Notebook(window)
        tabs.pack(fill="both", expand=True)
        page: ttk.Frame

        def new_page(title: str) -> ttk.Frame:
            frame = ttk.Frame(tabs, padding=app.px(12))
            frame.columnconfigure(1, weight=1)
            tabs.add(frame, text=title)
            return frame

        def add(label: str, name: str, kind: str, **options: Any) -> None:
            value = getattr(s, name)
            row = page.grid_size()[1]
            var: tk.Variable
            widget: tk.Widget
            if kind == "check":
                var = tk.BooleanVar(value=value)
                widget = ttk.Checkbutton(page, variable=var, text=options.get("text", ""))
            elif kind == "number":
                var = tk.IntVar(value=value)
                widget = ttk.Spinbox(page, textvariable=var, from_=options["low"], to=options["high"], width=8)
            elif kind == "choice":
                var = tk.StringVar(value=value)
                widget = ttk.Combobox(page, textvariable=var, values=options["values"], state="readonly")
            elif kind == "models":  # those of the chosen service, or any other that is typed in
                var = tk.StringVar(value=value)
                models = ttk.Combobox(page, textvariable=var)
                service = self.vars["task_service"]
                models.configure(postcommand=lambda: models.configure(values=["", *s.own_models(service.get()), *(providers.PROVIDERS[service.get()].models if service.get() in providers.PROVIDERS else ())]))
                widget = models
            else:
                var = tk.StringVar(value=value)
                widget = ttk.Entry(page, textvariable=var, width=46, show="•" if kind == "secret" else "")
            ttk.Label(page, text=label).grid(row=row, column=0, sticky="w", pady=app.px(3), padx=(0, app.px(10)))
            widget.grid(row=row, column=1, sticky="we" if kind in ("text", "secret", "choice") else "w", pady=app.px(3))
            self.vars[name] = var

        def note(text: str, link: str = "") -> None:
            label = ttk.Label(page, text=text, foreground="#0b57d0" if link else "#666", wraplength=app.px(560))
            label.grid(row=page.grid_size()[1], column=0, columnspan=2, sticky="w", pady=(0, app.px(4)))
            if link:
                label.configure(cursor="hand2")
                label.bind("<Button-1>", lambda _: webbrowser.open(link))

        def box(label: str, text: str, height: int) -> tk.Text:
            row = page.grid_size()[1]
            ttk.Label(page, text=label).grid(row=row, column=0, sticky="nw", pady=app.px(3), padx=(0, app.px(10)))
            field = tk.Text(page, width=46, height=height, font=("Segoe UI", 10))
            field.insert("1.0", text)
            field.grid(row=row, column=1, sticky="we", pady=app.px(3))
            return field

        page = new_page("Working")
        add("Mode", "mode", "choice", values=list(modes.NAMES))
        add("Default browser", "preferred_browser", "choice", values=list(apps.BROWSERS))
        add("Browser profile", "browser_profile", "choice", values=["last", "ask", *dict.fromkeys(p.name for p in names.profiles(s.preferred_browser))])
        note("ask: when a browser has several profiles, I ask each time which one to open. last: the one used last.")
        add("New emails in", "mail_service", "choice", values=["gmail", "outlook"])
        add("Speed of the mouse", "speed", "choice", values=list(inputs.SPEEDS))
        add("Colour of drawings", "mark_color", "choice", values=list(COLORS))
        if product.ONLINE_AI:
            add("Research", "research_in_browser", "check", text="in my browser tabs, with notes in Notepad (off: it searches by itself)")
            add("Screenshots", "screenshots", "choice", values=["auto", "always", "never"])
        add("Pause", "pause_when_user_moves_mouse", "check", text="while I use the mouse or keyboard")
        add("Go on after seconds without me", "resume_seconds", "number", low=1, high=30)
        add("Ask", "ask_before_every_action", "check", text="before every action")
        add("Auto-send after seconds (0 = always ask)", "send_countdown_seconds", "number", low=0, high=30)
        if product.ONLINE_AI:
            add("Most steps for one task", "max_steps", "number", low=3, high=80)

        self.pc_keys: dict[str, tk.BooleanVar] = {}
        if product.SERVER:
            page = new_page("Account")
            self._account(page)
            add("Activation key", "activation_key", "secret")
            ttk.Button(page, text="Copy the key", command=self._copy_key).grid(row=page.grid_size()[1], column=1, sticky="w")
            note("Keep a copy of it. You need it on another laptop, or after setting up Windows again.")
            note(f"{product.NAME} {product.VERSION}" + (f"   Help: {product.SUPPORT}" if product.SUPPORT else ""))
            if product.PRIVACY:
                note("Privacy policy", product.PRIVACY)
        elif product.ONLINE_AI:
            self._own_keys(page := new_page("AI services"), add, note, s)

        page = new_page("Tasks")
        note("Longer tasks, such as “find buses to Mysore tomorrow” or “fill in this form”, need an AI that decides each step. Clear single commands work without it.")
        add("Who does them", "task_ai", "choice", values=list(taskbrain.CHOICES))
        add("Errors in code", "search_errors", "check", text="look them up in the browser when the AI cannot solve them (without your names and folders)")
        note("laptop: an AI on this laptop, through the free program Ollama. Nothing leaves the laptop. It needs a graphics card with about 8 GB.", "https://ollama.com")
        here = taskbrain.on_this_pc()
        if here:
            add("AI on this laptop", "local_model", "choice", values=["", *here])
            note(f"Found: {', '.join(here)}. Empty: I use {here[0]}.")
        else:
            note("No fitting AI was found on this laptop. After installing Ollama, type in a terminal: ollama pull qwen3.5:9b (6.6 GB).")
        note("online: works on every laptop and needs an API key, but the text of the window in front is sent to the service you choose while a task runs and when you say something in your own words (also while you are still speaking).")
        add("Service for online", "task_service", "choice", values=list(taskbrain.SERVICES))
        note("own: any other service that works like OpenAI's, with an address like https://api.example.com/v1. Model: choose one, or type the name of any other. Empty: automatic.")
        add("Model", "task_model", "models")
        add("Pictures", "task_eyes", "choice", values=["ask", "on", "off"])
        note("Some windows, such as games, maps and drawings, have no text I can read. Then a picture of that one window helps, if the AI can see. ask: I ask before the first one goes to the service. Password boxes are painted over.")
        keys_here = {} if product.ONLINE_AI else {n: k for n, k in keys_on_this_pc().items() if n in taskbrain.SERVICES}
        if not product.ONLINE_AI:
            self.pc_keys = {n: tk.BooleanVar(value=n in s.keys_from_this_pc) for n in keys_here}
        parts: dict[str, list[Any]] = {}  # what belongs to each service; only the chosen one is shown
        for name in taskbrain.SERVICES:
            there = set(page.winfo_children())
            if name == "own":
                add("Address", "own_api_address", "text")
                add("Key", "own_api_key", "secret")
                note("It stays on this laptop and goes only to that address. A paid service costs money with every step.")
            elif not product.ONLINE_AI:
                service = providers.PROVIDERS[name]
                add(f"{service.title.partition(' (')[0]} key", f"{name}_api_key", "secret")
                note(f"{service.terms} The key stays on this laptop and goes only there. Get one: {service.key_page.removeprefix('https://')}", service.key_page)
                if name in keys_here:
                    ttk.Checkbutton(page, variable=self.pc_keys[name], text="or use the key that is already on this PC").grid(row=page.grid_size()[1], column=1, sticky="w")
            parts[name] = [w for w in page.winfo_children() if w not in there]

        def only_chosen(*_: object) -> None:
            for name, widgets in parts.items():
                for w in widgets:
                    w.grid() if name == self.vars["task_service"].get() else w.grid_remove()

        self.vars["task_service"].trace_add("write", only_chosen)
        only_chosen()
        note("off: longer tasks are not done.")

        page = new_page("Making")
        note("“Design a 4 bit counter in Verilog”, “write a program that counts words”: Sky writes files into Documents\\Sky Agent and tries them with the programs on this PC. It uses the AI chosen under Tasks.")
        add("Making things", "workshop", "choice", values=["each start", "one yes", "off"])
        note("each start: I ask before I run anything. one yes: I ask once for each piece of work, and again if code seems to do more than work in its folder.")
        note("There is no closed-off area: what you allow runs like any other program on your PC.")
        tools = bench.on_this_pc()
        note("Found here: " + (", ".join(tools) or "none") + ". I install nothing. More free ones: " + ", ".join(t for t in bench.TOOLS if t not in tools) + ".")

        page = new_page("Voice")
        add("Microphone", "hands_free", "check", text="keep listening until I switch it off")
        add("Wake word", "wake_word", "check", text="only obey speech that starts with “Sky”")
        add("Speak", "speak_replies", "check", text="replies out loud")
        if product.ONLINE_AI:
            add("Names and words I say", "vocabulary", "text")
            add("On this PC", "local_speech", "check", text="understand plain commands here, at once and without internet (English; 30 to 220 MB)")
            add("Names on this PC", "share_names", "check", text="send names of browser profiles, desktop shortcuts and open apps along, so they are heard right")
            add("Language (en, hi, … or empty)", "voice_language", "text")
        else:
            note("Your voice is understood on this laptop, in English. It is not sent anywhere, unless you allow the next one.")
            add("Online ears", "online_ears", "choice", values=["ask", "on", "off"])
            note("on: the sound of what you say while I listen, and the names in the window, also go to your online AI (only NVIDIA so far). It hears about twice as many sentences right in a noisy room. ask: I ask you once, when I could not hear you well.")
            megabytes = ears.MODELS[ears.BETTER][1] // 1_000_000
            if ears.better_possible():
                add("Better hearing", "exact_hearing", "check", text="hear words more exactly, with a larger speech recognition")
                note(f"It listens once more when a sentence was not clear, which takes about half a second. Clear commands stay as quick. It is downloaded once ({megabytes} MB) and needs 0.9 GB of memory.")
            else:
                note("Better hearing, with a larger speech recognition, needs a PC with 12 GB of memory or more.")

        page = new_page("Privacy")
        note("The log only says when something was done, what kind of action it was and whether it worked. It holds no words, names or addresses, and stays on this laptop for 30 days.")
        add("Finding faults", "detailed_log", "check", text="also keep what I said and what was done, for 7 days")
        if not product.ONLINE_AI:
            add("Conversation", "remember_talk", "check", text="remember what we talked about and did for 30 days")
            note("What you tell me to remember, and our conversation, are kept in one file on this laptop. Passwords, codes and card numbers are never kept.")
        ttk.Button(page, text="Clear the history now", command=self._clear_history).grid(row=page.grid_size()[1], column=1, sticky="w")

        page = new_page("Updates")
        note(f"You have {product.NAME} {product.VERSION}.")
        add("New versions", "updates", "choice", values=list(updates.CHOICES))
        note("auto: I look twice a day, download a new version quietly, and install it when you quit me or start me the next time. Never in the middle of your work.")
        note("ask: I tell you and wait for your yes. off: I only look when you say so.")
        ttk.Button(page, text="Look for updates now", command=app.look_for_update).grid(row=page.grid_size()[1], column=1, sticky="w", pady=app.px(4))
        note("To look, I ask for one small file from the place where new versions are published. Nothing about you is sent. I install only what is signed by the makers of this program.")
        note("Your settings, keys and what I remember stay as they are.")

        page = new_page("About me")
        self.about = box("Standing instructions", s.about_me, 6)
        note("For example: My name is … . Save files in D:\\Work. You can also say “remember that I …”.")
        self.known = None
        if not product.ONLINE_AI and app.agent:
            self.known = box("What I remember", app.agent.mind.lines(), 6)
            note("One per line, such as “my exam is on Friday”. Take a line away and I forget it.")
        self.notes_store = Notes(DATA_DIR / "notes.json")
        lines = "\n".join(f"{a}: {n}" for a, notes in self.notes_store.all().items() for n in notes)
        self.notes = box("Notes for single apps", lines, 6)
        note("One per line, such as “Gmail: sign as …”.")

        buttons = ttk.Frame(window)
        buttons.pack(fill="x", pady=(app.px(10), 0))
        ttk.Button(buttons, text="Save", command=self.save).pack(side="right")
        self.test_button = ttk.Button(buttons, text="Test keys" if product.ONLINE_AI else "Test the AI", command=self.test)
        self.test_button.pack(side="right", padx=app.px(6))
        self.result = ttk.Label(buttons, text="", wraplength=app.px(430))
        self.result.pack(side="left")

    def _clear_history(self) -> None:
        if not messagebox.askyesno("Clear the history", "Delete all logs of what was done, and our conversation? This cannot be undone.", parent=self.window):
            return
        count = clear_history()
        if self.app.agent:
            self.app.agent.memory.clear()
            self.app.agent.mind.clear_talk()
            self.app.agent.graph.clear()
        self._tell(self.result, f"Deleted {count} log file{'s' if count != 1 else ''}.")

    def _copy_key(self) -> None:
        self.window.clipboard_clear()
        self.window.clipboard_append(self.app.settings.activation_key)

    @staticmethod
    def _tell(label: ttk.Label, text: str) -> None:
        label.configure(text=text)

    def _account(self, page: ttk.Frame) -> None:
        """Plan and payment. The server says what can be bought."""
        app, settings = self.app, self.app.settings
        state = ttk.Label(page, text="Asking the server…", wraplength=app.px(560))
        state.grid(row=0, column=0, columnspan=2, sticky="w")
        offers = ttk.Frame(page)
        offers.grid(row=1, column=0, columnspan=2, sticky="we", pady=app.px(8))

        def ask(work: Callable[[], Callable[[], None]]) -> None:
            """``work`` talks to the server in the background and returns what to do in the window."""

            def run() -> None:
                try:
                    then = work()
                except account.AccountError as error:
                    then = functools.partial(self._tell, state, str(error))
                app.ui_queue.put(lambda: then() if self.window.winfo_exists() else None)

            threading.Thread(target=run, daemon=True).start()

        def buy(plan: str) -> None:
            def work() -> Callable[[], None]:
                url = account.payment_page(settings, plan)

                def then() -> None:
                    webbrowser.open(url)
                    state.configure(text="Please pay on the page in your browser. Your plan starts a moment later; open this window again to see it.")

                return then

            ask(work)

        def stop() -> None:
            if not messagebox.askyesno(product.NAME, "Cancel your subscription? You can use what you paid for until its end.", parent=self.window):
                return

            def work() -> Callable[[], None]:
                account.cancel(settings)
                return refresh

            ask(work)

        def show(info: dict[str, Any]) -> None:
            state.configure(text=account.describe(info))
            if info["days_left"]:
                app.plan_ended = ""  # just paid: go on at once
            for old in offers.winfo_children():
                old.destroy()
            for offer in info["offers"]:
                line = ttk.Frame(offers)
                line.pack(fill="x", pady=app.px(2))
                ttk.Button(line, text=f"{offer['title']}: ₹{offer['price_inr']} a month", command=functools.partial(buy, offer["plan"]), width=26).pack(side="left")
                ttk.Label(line, text=offer["about"], foreground="#666").pack(side="left", padx=app.px(10))
            if info["renews"]:
                ttk.Button(offers, text="Cancel subscription", command=stop).pack(anchor="w", pady=app.px(6))

        def refresh() -> None:
            def work() -> Callable[[], None]:
                info = account.status(settings)
                return lambda: show(info)

            ask(work)

        refresh()

    def _own_keys(self, page: ttk.Frame, add: Callable[..., None], note: Callable[..., None], s: Settings) -> None:
        """The developer version works with your own AI keys."""
        add("Groq key", "groq_api_key", "secret")
        note("Needed for voice and for working on the screen. Empty = the GROQ_API_KEY environment variable. Get one: console.groq.com/keys", "https://console.groq.com/keys")
        for name in ("gemini", "nvidia", "zai", "openrouter", "deepgram"):
            service = providers.PROVIDERS[name]
            add(f"{service.title} key", f"{name}_api_key", "secret")
            note(f"{service.terms} Get a free key: {service.key_page.removeprefix('https://')}", service.key_page)
        row = page.grid_size()[1]
        ttk.Label(page, text="Use the key already on this PC").grid(row=row, column=0, sticky="w", padx=(0, self.app.px(10)))
        ticks = ttk.Frame(page)
        ticks.grid(row=row, column=1, sticky="w", pady=self.app.px(3))
        self.pc_keys = {n: tk.BooleanVar(value=n in s.keys_from_this_pc) for n in keys_on_this_pc()}
        for name, tick in self.pc_keys.items():
            title = providers.PROVIDERS[name].title.split(" (")[0]
            ttk.Checkbutton(ticks, variable=tick, text=title).pack(side="left", padx=(0, self.app.px(10)))
        if not self.pc_keys:
            ttk.Label(ticks, text="none found").pack(side="left")
        note("If such a key belongs to a paid account, using it can cost money.")
        add("Main brain", "others_first", "check", text="the other services do everything first; Groq is the backup")
        add("Other services", "others_see_screen", "check", text="may see my screen, but only when Groq is used up")
        note("Both off: they only get research, writing and questions, never your screen.")
        add("Ollama model on this PC", "local_model", "text")
        note("For example qwen3.5:9b. Free, private and without limits, but slow and it needs a lot of memory.")
        note("Keys typed here are saved in data\\settings.json on this PC.")

    def _values(self) -> Settings:
        """The settings as they are in this window, not saved yet."""
        s = replace(self.app.settings)
        for name, var in self.vars.items():
            try:
                value = var.get()
            except tk.TclError:
                continue
            setattr(s, name, value.strip() if isinstance(value, str) else value)
        s.task_model = taskbrain.model_name(s.task_model)
        if s.task_model and s.task_service in providers.PROVIDERS and not any(s.task_model in (*p.models, *s.own_models(n)) for n, p in providers.PROVIDERS.items()):
            s.custom_models = {**s.custom_models, s.task_service: [s.task_model, *s.own_models(s.task_service)][:30]}  # offered again the next time
        s.about_me = self.about.get("1.0", "end").strip()
        s.keys_from_this_pc = [n for n in s.keys_from_this_pc if n not in self.pc_keys] + [
            n for n, tick in self.pc_keys.items() if tick.get()
        ]
        return s

    def save(self) -> None:
        new = self._values()
        switched_off = self.app.settings.exact_hearing and not new.exact_hearing
        for item in fields(new):
            setattr(self.app.settings, item.name, getattr(new, item.name))
        notes: dict[str, list[str]] = {}
        for line in self.notes.get("1.0", "end").splitlines():
            name, colon, text = line.partition(":")
            if colon and name.strip() and text.strip():
                notes.setdefault(name.strip(), []).append(text.strip())
        self.notes_store.replace(notes)
        new.save()
        self.app.quota_told = False
        old, self.app.agent = self.app.agent, None
        if old:
            old.graph.close()  # Windows cannot delete a file that is open
        self.app._start_agent()
        if old and self.app.agent:  # keep the conversation
            self.app.agent.memory, self.app.agent.results = old.memory, old.results
            self.app.agent.last_task = old.last_task
            self.app.agent.mind = old.mind
            self.app.agent.graph.now = old.graph.now
            if self.known is not None:
                old.mind.correct(self.known.get("1.0", "end"))
            self.app.agent.brain = old.brain
            if not product.ONLINE_AI:
                self.app.agent.groq = old.brain
        if switched_off and ears.installed(ears.BETTER) and messagebox.askyesno(
                "Better hearing", "Better hearing is off. Shall I also remove its files (670 MB)? You can download them again at any time.", parent=self.window):
            def remove() -> None:
                if self.app.ears.ready:
                    self.app.ears.load()  # the other recognition first: files in use cannot be removed
                ears.remove(ears.BETTER)

            threading.Thread(target=remove, daemon=True).start()
        self.window.destroy()

    def test(self) -> None:
        settings = self._values()
        self.test_button.configure(state="disabled")
        self.result.configure(text="Testing…", foreground="#666")

        def show(text: str) -> None:
            if self.window.winfo_exists():
                self.result.configure(text=text, foreground="green" if "✗" not in text else "red")
                self.test_button.configure(state="normal")

        def work() -> None:
            text = "\n".join([*check_services(settings), *taskbrain.check(settings)])
            self.app.ui_queue.put(lambda: show(text))

        threading.Thread(target=work, daemon=True).start()


class UpdateDialog:
    """There is a newer version: what is new, and "Update now" or "Later"."""

    def __init__(self, app: App, update: updates.Update) -> None:
        self.app, self.update = app, update
        window = self.window = tk.Toplevel(app.root)
        window.title(f"{product.NAME}: update")
        window.attributes("-topmost", True)
        window.resizable(False, False)
        window.configure(padx=app.px(20), pady=app.px(16))
        window.bind("<Escape>", lambda _: window.destroy())
        wide = app.px(430)
        ttk.Label(window, text=f"Version {update.version} is here", font=("Segoe UI Semibold", 15)).pack(anchor="w")
        ttk.Label(window, text=f"You have {product.VERSION}. Your settings, keys and what I remember stay. I close, update and start again; that takes about a minute.", wraplength=wide, foreground="#555").pack(anchor="w", pady=app.px(8))
        if update.notes:
            notes = tk.Text(window, width=10, height=min(10, max(3, update.notes.count("\n") + 2)), wrap="word", font=("Segoe UI", 10), relief="flat", padx=app.px(8), pady=app.px(6))
            notes.insert("1.0", update.notes)
            notes.configure(state="disabled")
            notes.pack(fill="x", pady=(0, app.px(8)))
        self.result = ttk.Label(window, text="", wraplength=wide, foreground="#555")
        self.result.pack(anchor="w")
        buttons = ttk.Frame(window)
        buttons.pack(fill="x", pady=(app.px(8), 0))
        self.go = ttk.Button(buttons, text="Update now", command=self.start)
        self.go.pack(side="right")
        ttk.Button(buttons, text="Later", command=window.destroy).pack(side="right", padx=app.px(6))
        self.shown = -1

    def _say(self, text: str, bad: bool = False) -> None:
        if self.window.winfo_exists():
            self.result.configure(text=text, foreground="#c2334d" if bad else "#555")
            if bad:
                self.go.configure(state="normal")

    def start(self) -> None:
        app = self.app
        self.go.configure(state="disabled")
        self._say("Getting it…")
        app.update_wanted = True

        def progress(percent: int) -> None:
            if percent != self.shown:
                self.shown = percent
                app.ui_queue.put(functools.partial(self._say, f"Getting it: {percent}% of {self.update.size / 1e6:.0f} MB"))

        def done() -> None:
            self._say("I close now and am back in about a minute.")
            app.update_now()

        def work() -> None:
            if app.get_update(self.update, progress):
                app.ui_queue.put(done)
            else:
                app.update_wanted = False
                app.ui_queue.put(functools.partial(self._say, "It could not be downloaded. Is this laptop online, and is there room on the disk? Please try again.", True))

        threading.Thread(target=work, name="sky-update", daemon=True).start()


class WelcomeDialog:
    """The first start of a customer's copy: what it does with their data, and the activation key."""

    def __init__(self, app: App) -> None:
        self.app = app
        window = self.window = tk.Toplevel(app.root)
        window.title(f"Welcome to {product.NAME}")
        window.attributes("-topmost", True)
        window.configure(padx=app.px(20), pady=app.px(16))
        wide = app.px(460)
        ttk.Label(window, text=f"Welcome to {product.NAME}", font=("Segoe UI Semibold", 15)).pack(anchor="w")
        ttk.Label(window, wraplength=wide, justify="left", text=(
            "Tell your laptop what to do, by voice or text, and it does it for you.\n\n"
            + (
                "To do that, it sends your instructions, your voice while the microphone is on, and the text (sometimes "
                "a picture) of the window it works in to our server and the AI companies we use. The names of your browser "
                "profiles, desktop shortcuts and open apps go along, so that they are heard right (you can switch that off). "
                "Do not use it with secret documents. " if product.ONLINE_AI else
                f"Its AI runs on this laptop. It is downloaded once, now ({brain.MEGABYTES + sum(ears.MODELS[m][1] for m in ears.wanted()) // 1_000_000} MB with the speech recognition). Your voice, your "
                "instructions and what is on your screen stay here; only your key and a code for this laptop go to our server, to check your plan. If you choose an online AI with a key of your own, your words and the text on your screen go to that company. "
            )
            + "It asks you before it sends, pays or deletes anything, but it can make mistakes: press Esc twice to stop it. You must be 18 or older."
        )).pack(anchor="w", pady=(app.px(8), app.px(10)))  # fmt: skip
        if product.PRIVACY:
            link = ttk.Label(window, text="Read the privacy policy", foreground="#0b57d0", cursor="hand2")
            link.bind("<Button-1>", lambda _: webbrowser.open(product.PRIVACY))
            link.pack(anchor="w")
        self.agreed = tk.BooleanVar(value=app.settings.accepted_terms)
        ttk.Checkbutton(window, text="I am 18 or older and I agree", variable=self.agreed).pack(anchor="w", pady=app.px(6))
        self.trial = ttk.Button(window, text="Start my free trial", command=lambda: self.activate(trial=True))
        self.trial.pack(fill="x", ipady=app.px(4), pady=(0, app.px(10)))
        ttk.Label(window, text="or enter your activation key").pack(anchor="w")
        self.key = ttk.Entry(window, width=52)
        self.key.insert(0, app.settings.activation_key)
        self.key.pack(fill="x", pady=(app.px(2), app.px(8)))
        self.key.bind("<Return>", lambda _: self.activate())
        self.result = ttk.Label(window, text="", wraplength=wide)
        self.result.pack(anchor="w")
        self.button = ttk.Button(window, text="Use this key", command=self.activate)
        self.button.pack(anchor="e")
        window.update_idletasks()
        x = (window.winfo_screenwidth() - window.winfo_reqwidth()) // 2
        window.geometry(f"+{x}+{max(20, (window.winfo_screenheight() - window.winfo_reqheight()) // 4)}")
        self.key.focus_set()

    def activate(self, trial: bool = False) -> None:
        key = "" if trial else self.key.get().strip()
        if not self.agreed.get() or not (key or trial):
            self.result.configure(text="Please tick the box first." if not self.agreed.get() else "Please enter your activation key.", foreground="red")
            return
        new = replace(self.app.settings, activation_key=key, accepted_terms=True, device_id=self.app.settings.device_id or account.this_pc())
        self.button.configure(state="disabled")
        self.trial.configure(state="disabled")
        self.result.configure(text="Checking…", foreground="#666")

        def show(answer: str) -> None:
            if not self.window.winfo_exists():
                return
            if answer:
                self.result.configure(text=answer, foreground="red")
                self.button.configure(state="normal")
                self.trial.configure(state="normal")
                self.key.delete(0, "end")
                self.key.insert(0, new.activation_key)
                return
            s = self.app.settings
            s.activation_key, s.accepted_terms, s.device_id = new.activation_key, True, new.device_id
            s.save()
            self.window.destroy()
            s.plan_seen, self.app.plan_ended = time.time(), ""
            self.app._start_agent()
            self.app.ready()
            self.app.write(f"{product.NAME} is ready. Press Ctrl+Space and say “open Chrome”.")

        def work() -> None:
            try:
                if trial:
                    new.activation_key = account.start_trial(new)
                account.status(new)
                answer = ""
            except account.AccountError as error:
                answer = str(error)
            self.app.ui_queue.put(lambda: show(answer))

        threading.Thread(target=work, daemon=True).start()
