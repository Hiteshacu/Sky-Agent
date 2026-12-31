"""Settings, stored as JSON next to the app (data/settings.json)."""

from __future__ import annotations

import json
import os
import threading
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from . import lock, product, providers

DATA_DIR = product.data_dir()
SETTINGS_FILE = DATA_DIR / "settings.json"
_saving = threading.Lock()


@dataclass
class Settings:
    # Leave empty to use the GROQ_API_KEY environment variable (recommended).
    groq_api_key: str = ""
    # Customers: the key they got from you. It only works with your server (see server/).
    activation_key: str = ""
    device_id: str = ""  # a code for this PC (account.this_pc), so that the server can count devices
    accepted_terms: bool = False
    plan_seen: float = 0.0  # when the server last said that the plan is running
    # More free services (see providers.py). Empty = not used.
    gemini_api_key: str = ""
    nvidia_api_key: str = ""
    zai_api_key: str = ""
    openrouter_api_key: str = ""
    claude_api_key: str = ""  # these three cost money: only for longer tasks, and only if chosen there
    openai_api_key: str = ""
    grok_api_key: str = ""
    deepgram_api_key: str = ""  # voice only
    # Services whose key may be taken from this PC's environment variables, e.g. ["nvidia"].
    keys_from_this_pc: list[str] = field(default_factory=list)
    # Off: the other services only get research, writing and questions, never your screen.
    others_see_screen: bool = False
    # On: the other services do everything first, also the work on the screen; Groq is the backup.
    others_first: bool = False
    task_ai: str = "laptop"  # who does longer tasks: laptop (a capable model in Ollama) | online (only if switched on) | off
    chosen: bool = False  # the user has answered the first window: AI on this laptop, or an API key
    setting_up: str = ""  # the model that is being loaded for this laptop, so that it goes on after a restart
    task_service: str = "nvidia"  # which online service: one of taskbrain.SERVICES
    task_model: str = ""  # which of its models; empty: automatic, the first one in providers.py that works
    custom_models: dict[str, list[str]] = field(default_factory=dict)  # names of models the user typed in, by service
    task_eyes: str = "ask"  # a picture of the window for the online AI if its text is not enough: ask (once) | on | off
    online_ears: str = "ask"  # the sound of a sentence for the online AI, which hears better than this PC: ask (once) | on | off
    own_api_address: str = ""  # any other service that speaks the same protocol as OpenAI: https://.../v1
    own_api_key: str = ""
    workshop: str = "each start"  # making things with files and programs: each start | one yes | off (see workshop.py)
    local_model: str = ""  # an Ollama model on this PC, e.g. "qwen3.5:9b": free, private, slow
    vision_model: str = "qwen/qwen3.8-27b"
    text_models: list[str] = field(
        default_factory=lambda: ["openai/gpt-oss-120b", "qwen/qwen3.8-27b", "openai/gpt-oss-20b"]
    )
    # "auto": send a screenshot only when the control list is not enough.
    # drive: real mouse and keyboard | background: without them | guide: explain and draw |
    # dry-run: only show what would be done
    mode: str = "drive"
    screenshots: str = "auto"  # auto | always | never
    # 0 (default): sending a message or post waits for your Allow.
    # More than 0: it goes ahead after that many seconds unless you press Cancel or Esc Esc.
    # Deleting, paying and account changes always need an explicit Allow.
    send_countdown_seconds: int = 0
    ask_before_every_action: bool = False
    max_steps: int = 25
    speak_replies: bool = False
    # Ctrl+Space keeps listening until pressed again (or after minutes of silence).
    hands_free: bool = True
    listening_timeout_minutes: int = 5
    # Names and words you often say, so they are spelled right.
    vocabulary: str = "Chrome, WhatsApp, Notepad, YouTube, Groq"
    # Send the names of browser profiles, desktop shortcuts and open apps along with speech, so they are heard right.
    share_names: bool = True
    # Only obey spoken words that start with "Sky" (for rooms with other people).
    wake_word: bool = False
    # Understand plain commands on this PC, without internet (a download of 30 to 220 MB, once).
    local_speech: bool = True
    exact_hearing: bool = True  # a larger speech recognition for doubtful sentences (487 MB once, 0.9 GB of memory; only on PCs with enough of it)
    voice_language: str = ""  # e.g. "en" or "hi"; empty lets Whisper detect it
    hotkey: str = "ctrl+space"
    pause_when_user_moves_mouse: bool = True
    resume_seconds: int = 1  # it goes on by itself when the user has not touched anything for this long
    preferred_browser: str = "chrome"
    browser_profile: str = "last"  # for a browser with several profiles: last | ask | the name of the one to open
    since: int = 2  # which defaults this file was written with: see load()
    mail_service: str = "gmail"  # where new emails are written: gmail | outlook
    # Research opens pages in your browser and writes into Notepad. Off: Groq searches by itself.
    research_in_browser: bool = True
    search_errors: bool = True  # an error in code that the AI cannot solve is looked up on the web, without names and paths
    speed: str = "balanced"  # deliberate | balanced | fast
    mark_color: str = "violet"  # drawings on the screen
    detailed_log: bool = False  # also keep what was said and done, for finding faults; deleted after a week
    updates: str = "auto"  # new versions of this program: auto (download, install at the next quit or start) | ask | off
    remember_talk: bool = True  # keep the conversation for 30 days, on this PC only (data/memory.json)
    about_me: str = ""  # standing instructions, e.g. "My name is ...; save files to D:\\Work"

    @property
    def api_key(self) -> str:
        return self.groq_api_key.strip() or os.environ.get("GROQ_API_KEY", "").strip()

    def own_models(self, service: str) -> list[str]:
        """The models of this service that the user added by name."""
        names = self.custom_models.get(service)
        return [n for n in names if isinstance(n, str) and n] if isinstance(names, list) else []

    def other_keys(self) -> dict[str, str]:
        """Keys of the other services that may be used."""
        keys = {name: getattr(self, f"{name}_api_key").strip() for name in providers.PROVIDERS if name not in ("local", "sky")}
        if product.SERVER:
            keys["sky"] = self.activation_key.strip()
        for name in keys:
            if name in self.keys_from_this_pc:
                keys[name] = keys[name] or keys_on_this_pc().get(name, "")
        return {name: key for name, key in keys.items() if key}

    @classmethod
    def load(cls) -> Settings:
        data: dict[str, object] = {}
        for file in (SETTINGS_FILE, SETTINGS_FILE.with_suffix(".old")):  # the second one if the power went off while saving
            try:
                read = json.loads(file.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(read, dict):
                data = read
                break
        plain = asdict(cls())
        known = {n for n, v in plain.items() if n in data and _same_kind(data[n], v)}  # a wrong value must not stop the program
        if "resume_seconds" not in data and data.get("mark_color") == "yellow":
            del data["mark_color"]  # the old standard colour, not the user's choice
        if data.get("since", 1) == 1:  # "ask" was the default, not a choice, and being asked at every "open Chrome" was what annoyed most
            known -= {"browser_profile"} if data.get("browser_profile") == "ask" else set()
        known -= {"since"}
        return cls(**{k: lock.open_(str(v)) if k.endswith("_key") else v for k, v in data.items() if k in known})  # type: ignore[arg-type]

    def save(self) -> None:
        """Never a half written file: the new one is written beside it and takes its place in one go. Keys are locked to
        this Windows account, so that a copied file is worth nothing elsewhere."""
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        text = json.dumps({n: lock.close(v) if n.endswith("_key") and v else v for n, v in asdict(self).items()}, indent=2)
        new = SETTINGS_FILE.with_suffix(".new")
        with _saving:
            for target in (SETTINGS_FILE, SETTINGS_FILE.with_suffix(".old")):  # twice the same, so that a removed key is gone from both
                new.write_text(text, encoding="utf-8")
                os.replace(new, target)


def _same_kind(value: object, plain: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) if isinstance(plain, (int, float)) and not isinstance(plain, bool) else type(value) is type(plain)


def keys_on_this_pc() -> dict[str, str]:
    """Keys of other services in the environment variables. Only used after the user agrees."""
    return {
        name: value
        for name, provider in providers.PROVIDERS.items()
        if name != "sky" and (value := next((v for k in provider.key_names if (v := os.environ.get(k, "").strip())), ""))
    }


def reports_dir() -> Path:
    return DATA_DIR / "reports"


def logs_dir() -> Path:
    return DATA_DIR / "logs"


KEPT_DAYS = {"activity": 30, "details": 7}


def write_log(kind: str, entry: dict[str, object]) -> None:
    """Add a line to the log of today and throw away the old ones of this kind."""
    try:
        logs_dir().mkdir(parents=True, exist_ok=True)
        today = logs_dir() / f"{kind}-{datetime.now():%Y-%m-%d}.jsonl"
        if not today.exists():
            for old in logs_dir().glob(f"{kind}-*.jsonl"):
                if time.time() - old.stat().st_mtime > KEPT_DAYS[kind] * 86400:
                    old.unlink(missing_ok=True)
        with today.open("a", encoding="utf-8") as file:
            file.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        pass


def clear_history() -> int:
    """Delete every log of what was done. Returns how many files that were."""
    count = 0
    for old in logs_dir().glob("*.jsonl"):
        try:
            old.unlink()
            count += 1
        except OSError:
            pass
    return count
