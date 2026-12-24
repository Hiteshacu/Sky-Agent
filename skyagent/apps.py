"""Find and open apps, websites and browsers."""

from __future__ import annotations

import contextlib
import difflib
import json
import os
import re
import subprocess
import time
import urllib.parse
import winreg
from dataclasses import dataclass
from pathlib import Path

from . import names, winapi

BROWSERS: dict[str, tuple[str, ...]] = {
    # key: (exe name, names people say)
    "chrome": ("chrome.exe", "chrome", "google chrome", "google"),
    "brave": ("brave.exe", "brave", "brave browser"),
    "comet": ("comet.exe", "comet", "comet browser", "perplexity comet"),
    "edge": ("msedge.exe", "edge", "microsoft edge"),
    "firefox": ("firefox.exe", "firefox", "mozilla firefox", "mozilla"),
    "opera": ("opera.exe", "opera"),
}
# Used when the desktop app is not installed.
WEB_APPS: dict[str, str] = {
    "bookmyshow": "https://in.bookmyshow.com/",
    "redbus": "https://www.redbus.in/",
    "whatsapp": "https://web.whatsapp.com/",
    "youtube": "https://www.youtube.com/",
    "gmail": "https://mail.google.com/",
    "email": "https://mail.google.com/",
    "google": "https://www.google.com/",
    "spotify": "https://open.spotify.com/",
    "telegram": "https://web.telegram.org/",
    "instagram": "https://www.instagram.com/",
    "facebook": "https://www.facebook.com/",
    "twitter": "https://x.com/",
    "x": "https://x.com/",
    "linkedin": "https://www.linkedin.com/",
    "chatgpt": "https://chatgpt.com/",
    "outlook": "https://outlook.live.com/",
    "google drive": "https://drive.google.com/",
    "google docs": "https://docs.google.com/",
    "google sheets": "https://sheets.google.com/",
    "netflix": "https://www.netflix.com/",
    "amazon": "https://www.amazon.in/",
    "github": "https://github.com/",
    "maps": "https://maps.google.com/",
    "google maps": "https://maps.google.com/",
    "flipkart": "https://www.flipkart.com/", "myntra": "https://www.myntra.com/", "meesho": "https://www.meesho.com/", "swiggy": "https://www.swiggy.com/", "zomato": "https://www.zomato.com/",
    "zerodha": "https://kite.zerodha.com/", "groww": "https://groww.in/", "upstox": "https://upstox.com/", "tradingview": "https://www.tradingview.com/", "moneycontrol": "https://www.moneycontrol.com/",
    "irctc": "https://www.irctc.co.in/", "makemytrip": "https://www.makemytrip.com/", "naukri": "https://www.naukri.com/", "hotstar": "https://www.hotstar.com/", "prime video": "https://www.primevideo.com/",
    "wikipedia": "https://www.wikipedia.org/", "reddit": "https://www.reddit.com/", "pinterest": "https://www.pinterest.com/", "quora": "https://www.quora.com/", "stack overflow": "https://stackoverflow.com/",
    "canva": "https://www.canva.com/", "figma": "https://www.figma.com/", "notion": "https://www.notion.so/", "gemini": "https://gemini.google.com/", "claude": "https://claude.ai/", "perplexity": "https://www.perplexity.ai/",
    "copilot": "https://copilot.microsoft.com/", "grok": "https://grok.com/", "deepseek": "https://chat.deepseek.com/", "mistral": "https://chat.mistral.ai/", "meta ai": "https://www.meta.ai/", "poe": "https://poe.com/",
    "google calendar": "https://calendar.google.com/", "calendar": "https://calendar.google.com/", "google photos": "https://photos.google.com/", "google slides": "https://slides.google.com/", "google meet": "https://meet.google.com/",
    "google translate": "https://translate.google.com/", "google news": "https://news.google.com/", "youtube music": "https://music.youtube.com/", "cricbuzz": "https://www.cricbuzz.com/", "udemy": "https://www.udemy.com/", "coursera": "https://www.coursera.org/",
}
SITE_TITLES = {"tradingview": "TradingView", "irctc": "IRCTC", "makemytrip": "MakeMyTrip", "whatsapp": "WhatsApp", "youtube": "YouTube", "linkedin": "LinkedIn", "chatgpt": "ChatGPT", "github": "GitHub"}
ALIASES: dict[str, str] = {
    "book my show": "bookmyshow", "bookmy show": "bookmyshow", "book myshow": "bookmyshow",
    "red bus": "redbus",
    "brave browser": "brave",
    "google chrome": "chrome", "microsoft edge": "edge", "file explorer": "explorer",
    "files": "explorer", "my computer": "explorer", "this pc": "explorer",
    "settings": "settings", "control panel": "control panel", "calc": "calculator",
    "cmd": "command prompt", "terminal": "terminal", "word": "word", "excel": "excel",
    "powerpoint": "powerpoint", "vs code": "visual studio code", "vscode": "visual studio code", "versus code": "visual studio code", "verses code": "visual studio code",
    "whats app": "whatsapp", "what's app": "whatsapp",
    "mail": "email", "e-mail": "email", "emails": "email", "my email": "email", "inbox": "email", "mailbox": "email",
}  # fmt: skip
# Windows built-ins that are not always in the Start menu list.
BUILTINS: dict[str, list[str]] = {
    "explorer": ["explorer.exe"],
    "settings": ["explorer.exe", "ms-settings:"],
    "control panel": ["control.exe"],
    "task manager": ["taskmgr.exe"],
    "command prompt": ["cmd.exe"],
    "powershell": ["powershell.exe"],
    "paint": ["mspaint.exe"],
    "snipping tool": ["explorer.exe", "ms-screenclip:"],
}
URL_SCHEMES = ("http://", "https://", "mailto:")
BROWSER_PROCESSES = frozenset(exe for exe, *_ in BROWSERS.values())


def site_name(name: str) -> str | None:
    """The web app a spoken name means ("whats app" -> "whatsapp"), if it is one."""
    wanted = _normalize(name)
    wanted = ALIASES.get(wanted, wanted)
    return wanted if wanted in WEB_APPS and wanted not in ("x", "google") else None


@dataclass(frozen=True, slots=True)
class App:
    name: str
    target: str  # AppUserModelID or file path from shell:AppsFolder


def _normalize(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9+#. ]+", " ", text.lower()).split())


class AppIndex:
    """The Start menu's app list, cached on disk for a day."""

    def __init__(self, cache_file: Path) -> None:
        self.cache_file = cache_file
        self._apps: list[App] | None = None

    def apps(self) -> list[App]:
        if self._apps is None:
            self._apps = self._load()
        return self._apps

    @property
    def loaded(self) -> bool:
        return self._apps is not None

    def refresh(self) -> None:
        self._apps = self._scan()
        self._save()

    def _load(self) -> list[App]:
        try:
            if time.time() - self.cache_file.stat().st_mtime < 86_400:
                data = json.loads(self.cache_file.read_text(encoding="utf-8"))
                return [App(**item) for item in data]
        except (OSError, ValueError, TypeError):
            pass
        self._apps = self._scan()
        self._save()
        return self._apps

    def _save(self) -> None:
        try:
            self.cache_file.parent.mkdir(parents=True, exist_ok=True)
            payload = [{"name": a.name, "target": a.target} for a in self._apps or []]
            self.cache_file.write_text(json.dumps(payload), encoding="utf-8")
        except OSError:
            pass

    @staticmethod
    def _scan() -> list[App]:
        command = (
            "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
            "Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress"
        )
        try:
            output = subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command", command],
                capture_output=True,
                timeout=30,
                creationflags=subprocess.CREATE_NO_WINDOW,
            ).stdout.decode("utf-8", "replace")
            items = json.loads(output or "[]")
        except (OSError, subprocess.SubprocessError, ValueError):
            return []
        if isinstance(items, dict):
            items = [items]
        return [App(str(i["Name"]), str(i["AppID"])) for i in items if i.get("Name")]

    def find(self, query: str) -> App | None:
        wanted = _normalize(ALIASES.get(_normalize(query), query))
        if not wanted:
            return None
        apps = self.apps()
        names = {a: _normalize(a.name) for a in apps}
        for test in (
            lambda n: n == wanted,
            lambda n: n.startswith(wanted + " ") or n.endswith(" " + wanted),
            lambda n: f" {wanted} " in f" {n} ",
        ):
            matches = [a for a in apps if test(names[a])]
            # Prefer the shortest name: "Google Chrome" over "Chrome Remote Desktop".
            if matches:
                return min(matches, key=lambda a: (len(a.name), a.name))
        # A slip in a word, not a word that is missing: "Visual Studio" is not "Visual Studio Code".
        alike = [n for n in names.values() if not set(n.split()) < set(wanted.split())]
        close = difflib.get_close_matches(wanted, alike, n=1, cutoff=0.8)
        if close:
            return next(a for a in apps if names[a] == close[0])
        return None


def _app_paths_exe(exe: str) -> str | None:
    """Find a program's path in the App Paths registry key."""
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            key = f"SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\App Paths\\{exe}"
            with winreg.OpenKey(hive, key) as handle:
                path = str(winreg.QueryValue(handle, None)).strip('"')
                if path and Path(path).exists():
                    return path
        except OSError:
            continue
    return None


def browser_key(name: str | None) -> str | None:
    if not name:
        return None
    wanted = _normalize(name)
    for key, (_, *spoken) in BROWSERS.items():
        if wanted == key or wanted in spoken:
            return key
    return None


def _profile_args(key: str, profile: str = "") -> list[str]:
    """Open Chromium browsers in this profile, else in the last-used one instead of the profile picker."""
    folder = names.user_data(key)
    if not folder:
        return []
    if profile:
        return [f"--profile-directory={profile}"]
    try:
        state_file = folder / "Local State"
        last = json.loads(state_file.read_text(encoding="utf-8")).get("profile", {}).get("last_used")
    except (OSError, ValueError, AttributeError):
        return []
    return [f"--profile-directory={last}"] if isinstance(last, str) and last else []


def browser_exe(key: str) -> str | None:
    exe = BROWSERS[key][0]
    found = _app_paths_exe(exe)
    if found:
        return found
    candidates = {
        "chrome": [r"%ProgramFiles%\Google\Chrome\Application\chrome.exe",
                   r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"],
        "brave": [r"%ProgramFiles%\BraveSoftware\Brave-Browser\Application\brave.exe",
                  r"%LOCALAPPDATA%\BraveSoftware\Brave-Browser\Application\brave.exe"],
        "edge": [r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"],
        "comet": [r"%LOCALAPPDATA%\Perplexity\Comet\Application\comet.exe",
                  r"%ProgramFiles%\Perplexity\Comet\Application\comet.exe"],
        "firefox": [r"%ProgramFiles%\Mozilla Firefox\firefox.exe"],
    }.get(key, [])  # fmt: skip
    return next((p for c in candidates if Path(p := os.path.expandvars(c)).exists()), None)


def installed_browsers() -> list[str]:
    return [key for key in BROWSERS if browser_exe(key)]


places = names.Places(installed_browsers)
FOLDERS = {
    "downloads": "shell:Downloads", "download": "shell:Downloads", "documents": "shell:Personal", "my documents": "shell:Personal",
    "pictures": "shell:My Pictures", "photos folder": "shell:My Pictures", "videos": "shell:My Video", "music folder": "shell:My Music",
    "desktop folder": "shell:Desktop", "recycle bin": "shell:RecycleBinFolder", "screenshots": "shell:Screenshots",
}  # fmt: skip
SETTINGS_PAGES = {
    "wifi": "network-wifi", "wi fi": "network-wifi", "network": "network", "internet": "network", "bluetooth": "bluetooth",
    "display": "display", "screen": "display", "brightness": "display", "sound": "sound", "volume": "sound", "battery": "batterysaver",
    "power": "powersleep", "keyboard": "typing", "mouse": "mousetouchpad", "touchpad": "devices-touchpad", "printer": "printers",
    "printers": "printers", "notification": "notifications", "notifications": "notifications", "storage": "storagesense",
    "apps": "appsfeatures", "default apps": "defaultapps", "date and time": "dateandtime", "language": "regionlanguage",
    "microphone": "privacy-microphone", "camera": "privacy-webcam", "personalization": "personalization", "wallpaper": "personalization-background",
    "background": "personalization-background", "theme": "themes", "windows update": "windowsupdate", "update": "windowsupdate", "about": "about", "startup apps": "startupapps", "startup": "startupapps",
}  # fmt: skip


def search_url(query: str) -> str:
    return "https://www.google.com/search?q=" + urllib.parse.quote_plus(query)


def normalize_url(text: str) -> str:
    text = text.strip()
    if text.lower().startswith(URL_SCHEMES):
        return text
    if re.fullmatch(r"[\w.-]+\.[a-z]{2,}(/\S*)?", text, re.IGNORECASE):
        return "https://" + text
    raise ValueError(f"Not a web address: {text!r}")


@dataclass(frozen=True, slots=True)
class OpenResult:
    message: str
    hwnd: int | None


def _wait_for_window(
    before: set[int], process: str | None, timeout: float, front_before: int = 0
) -> int | None:
    """Wait for a new window (or a window of ``process``) to come to the front.

    With ``front_before``, another existing window coming to the front also counts:
    apps such as Notepad open a new tab in their existing window.
    """
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        front = winapi.root_window(winapi.foreground_window())
        if front and winapi.is_app_window(front):
            front_process = winapi.window_info(front).process
            if front_before and front != front_before and front_process != "explorer.exe":
                if winapi.window_pid(front) != winapi.own_process_id():
                    return front
            new = front not in before
            # A new tab in an existing browser window brings that window forward.
            if (new and (not process or front_process == process)) or (
                process and front_process == process
            ):
                return front
        for window in winapi.app_windows():
            if window.hwnd not in before and (not process or window.process == process):
                winapi.focus_window(window.hwnd, timeout=1)
                return window.hwnd
        time.sleep(0.15)
    return None


def _existing_window(process: str) -> int | None:
    return next((w.hwnd for w in winapi.app_windows() if w.process == process), None)


def open_url(url: str, browser: str | None = None, *, local_file: bool = False, profile: str = "", apart: bool = False) -> OpenResult:
    """Open a web address in a new tab of the given (or default) browser and profile.

    ``local_file`` is only for reports this app wrote; the model cannot set it. ``apart``: in a window of its own.
    """
    if not (local_file and url.startswith("file:///")):
        url = normalize_url(url)
    key = browser_key(browser or (preferred_browser() if apart else None))
    if browser and key is None:
        raise ValueError(f"Unknown browser {browser!r}. Known: {', '.join(BROWSERS)}")
    before = {w.hwnd for w in winapi.app_windows()}
    if key:
        exe = browser_exe(key)
        if exe is None:
            raise FileNotFoundError(f"{key.title()} is not installed on this PC.")
        winapi.user32.AllowSetForegroundWindow(-1)
        subprocess.Popen([exe, *_profile_args(key, profile), *(["--new-window"] if apart else []), url], creationflags=subprocess.CREATE_NO_WINDOW)
        hwnd = _wait_for_window(before, BROWSERS[key][0], 10 if _existing_window(BROWSERS[key][0]) else 25)  # the first start on a slow PC
        where = key.title()
    else:
        os.startfile(url)
        hwnd = _wait_for_window(before, None, 10)
        where = "the default browser"
    if hwnd:
        winapi.focus_window(hwnd, timeout=2)
    return OpenResult(f"Opened {url} in {where}.", hwnd)


def open_app(index: AppIndex, name: str, new_window: bool = False) -> OpenResult:
    """Open (or switch to) an app by the name the user said."""
    wanted = _normalize(ALIASES.get(_normalize(name), name))
    key = browser_key(wanted)
    if key:
        exe_name = BROWSERS[key][0]
        existing = None if new_window else _existing_window(exe_name)
        if existing:
            winapi.focus_window(existing)
            return OpenResult(f"Switched to {key.title()}.", existing)
        exe = browser_exe(key)
        if exe is None:
            raise FileNotFoundError(
                f"{key.title()} is not installed on this PC. Installed browsers: "
                + (", ".join(installed_browsers()) or "none found")
            )
        before = {w.hwnd for w in winapi.app_windows()}
        subprocess.Popen(
            [exe, *_profile_args(key), "--new-window"], creationflags=subprocess.CREATE_NO_WINDOW
        )
        hwnd = _wait_for_window(before, exe_name, 10)
        if hwnd:
            winapi.focus_window(hwnd)
        return OpenResult(f"Opened {key.title()}.", hwnd)

    app = index.find(wanted)
    if app is None and wanted in BUILTINS:
        before = {w.hwnd for w in winapi.app_windows()}
        subprocess.Popen(BUILTINS[wanted], creationflags=subprocess.CREATE_NO_WINDOW)
        return OpenResult(f"Opened {wanted}.", _wait_for_window(before, None, 8))
    if app is None:
        if wanted in WEB_APPS:
            result = open_url(WEB_APPS[wanted], preferred_browser())
            return OpenResult(f"{wanted.title()} app is not installed; {result.message}", result.hwnd)
        raise FileNotFoundError(f"No app called {name!r} found in the Start menu.")

    if not new_window:
        title_match = _normalize(app.name)
        for window in winapi.app_windows():
            # A web page about "Calculator" is not the Calculator app.
            if window.process not in BROWSER_PROCESSES and title_match and title_match in _normalize(window.title):
                winapi.focus_window(window.hwnd)
                return OpenResult(
                    f"Switched to the existing {app.name} window.",
                    window.hwnd,
                )
    before = {w.hwnd for w in winapi.app_windows()}
    front_before = winapi.root_window(winapi.foreground_window())
    winapi.user32.AllowSetForegroundWindow(-1)
    subprocess.Popen(
        ["explorer.exe", f"shell:AppsFolder\\{app.target}"],
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    hwnd = _wait_for_window(before, None, 12, front_before)
    if hwnd:
        winapi.focus_window(hwnd)
    return OpenResult(f"Opened {app.name}.", hwnd)


def open_folder(name: str) -> OpenResult:
    """Downloads, Documents, a Settings page..."""
    wanted = _normalize(name)
    page = wanted.removesuffix(" settings").removesuffix(" setting")
    target = FOLDERS.get(wanted.removesuffix(" folder")) or FOLDERS.get(wanted)
    if target is None and page != wanted and page in SETTINGS_PAGES:
        target = "ms-settings:" + SETTINGS_PAGES[page]
    if target is None:
        raise FileNotFoundError(f"No folder or settings page called {name!r}.")
    before = {w.hwnd for w in winapi.app_windows()}
    front_before = winapi.root_window(winapi.foreground_window())
    subprocess.Popen(["explorer.exe", target], creationflags=subprocess.CREATE_NO_WINDOW)
    hwnd = _wait_for_window(before, None if target.startswith("ms-") else "explorer.exe", 6, front_before)
    if hwnd:
        winapi.focus_window(hwnd, timeout=1.5)
    return OpenResult(f"Opened {name}.", hwnd)


def show_folder(index: AppIndex, folder: Path, program: str = "") -> int:
    """A folder in the file explorer, or in a program that takes folders, such as VS Code. The window that shows its name, or 0."""
    if not folder.is_dir():
        raise OSError(f"{folder} is no folder")
    before = {(w.hwnd, w.title) for w in winapi.app_windows()}
    winapi.user32.AllowSetForegroundWindow(-1)
    if program and _normalize(program) not in ("explorer", "file explorer", "windows explorer"):
        app = index.find(_normalize(ALIASES.get(_normalize(program), program)))
        if app is None:
            raise FileNotFoundError(f"I find no program called {program}.")
        os.startfile(_program_file(app), arguments=f'"{folder}"')
    else:
        os.startfile(folder)
    end = time.monotonic() + 25
    while time.monotonic() < end:
        time.sleep(0.3)
        front = winapi.root_window(winapi.foreground_window())
        for w in winapi.app_windows():  # new, changed, or it was open already and came to the front
            if folder.name.lower() in w.title.lower() and ((w.hwnd, w.title) not in before or w.hwnd == front):
                winapi.focus_window(w.hwnd, timeout=1.5)
                return w.hwnd
    return 0


def _program_file(app: App) -> str:
    """What can be started together with a file: the program itself or its link in the Start menu. The list of apps loses the file on the way."""
    if app.target.lower().endswith(".exe") and Path(app.target).is_file():
        return app.target
    for root in ("APPDATA", "PROGRAMDATA"):
        menu = Path(os.environ.get(root) or "none") / "Microsoft" / "Windows" / "Start Menu" / "Programs"
        with contextlib.suppress(OSError):
            for link in menu.rglob("*.lnk"):
                if _normalize(link.stem) == _normalize(app.name):
                    return str(link)
    return f"shell:AppsFolder\\{app.target}"


def open_file(path: Path) -> int:
    """Show a document in the program that Windows uses for it; the window, if one came up. Never for programs or scripts."""
    if path.suffix.lower() not in _SHOWN or not path.is_file():
        raise OSError(f"{path.name} is not a document")
    before = {w.hwnd for w in winapi.app_windows()}
    front_before = winapi.root_window(winapi.foreground_window())
    winapi.user32.AllowSetForegroundWindow(-1)
    os.startfile(path)
    hwnd = _wait_for_window(before, None, 12, front_before)
    if hwnd:
        winapi.focus_window(hwnd, timeout=1.5)
    return hwnd or 0


_SHOWN = {".xlsx", ".xls", ".csv", ".docx", ".doc", ".pptx", ".ppt", ".pdf", ".txt", ".md", ".rtf", ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".mp3", ".mp4", ".wav", ".m4a"}


def open_place(place: names.Place, new_window: bool = False) -> OpenResult:
    """Open a browser profile, or something that lies on the desktop."""
    before = {w.hwnd for w in winapi.app_windows()}
    if place.kind != "profile":
        front_before = winapi.root_window(winapi.foreground_window())
        winapi.user32.AllowSetForegroundWindow(-1)
        os.startfile(place.target)
        hwnd = _wait_for_window(before, None, 10, front_before)
        if hwnd:
            winapi.focus_window(hwnd, timeout=1.5)
        return OpenResult(f"Opened {place.title} from the desktop.", hwnd)
    exe_name, exe = BROWSERS[place.browser][0], browser_exe(place.browser)
    if exe is None:
        raise FileNotFoundError(f"{place.browser.title()} is not installed on this PC.")
    if not new_window:
        for window in winapi.app_windows():
            if window.process == exe_name and _is_profile(winapi.app_id(window.hwnd), place.target):
                winapi.focus_window(window.hwnd)
                return OpenResult(f"Switched to the {place.title}.", window.hwnd)
    winapi.user32.AllowSetForegroundWindow(-1)
    subprocess.Popen([exe, f"--profile-directory={place.target}", "--new-window"], creationflags=subprocess.CREATE_NO_WINDOW)
    hwnd = _wait_for_window(before, exe_name, 10)
    if hwnd:
        winapi.focus_window(hwnd)
    return OpenResult(f"Opened the {place.title}.", hwnd)


def _is_profile(app_id: str | None, folder: str) -> bool:
    """Chromium marks each window with its profile: "Chrome" (Default) or "Chrome.UserData.Profile1"."""
    if not app_id:
        return False
    last = re.sub(r"[^a-z0-9]", "", app_id.split(".")[-1].lower())
    wanted = re.sub(r"[^a-z0-9]", "", folder.lower())
    return last == wanted if wanted != "default" else not re.search(r"\.(?:Profile|Guest|System)\w*$", app_id)


def window_profile(hwnd: int, browser: str) -> str:
    """The folder of the profile a browser window belongs to; "" if it does not say."""
    app_id = winapi.app_id(hwnd) if names.user_data(browser) else None
    return next((p.target for p in names.profiles(browser) if _is_profile(app_id, p.target)), "") if app_id else ""


_WINDOW_WORDS = re.compile(r"\s+(?:window|app|application|browser|screen|tab)$|^(?:the|my|this)\s+", re.IGNORECASE)


def window_names(window: winapi.WindowInfo) -> list[str]:
    """What people may call a window: its program, and the parts of its title."""
    parts = [p.strip() for p in re.split(r"\s+[-–—|]\s+", window.title) if p.strip()]
    key = next((k for k, (exe, *_) in BROWSERS.items() if window.process == exe), "")
    result = [window.process.removesuffix(".exe"), key, *(BROWSERS[key][1:] if key else ()), *parts[::-1][:3]]
    return [n for n in dict.fromkeys(result) if n and len(n) <= 60]


def find_window(name: str, windows: list[winapi.WindowInfo], cutoff: float = 0.74) -> winapi.WindowInfo | None:
    """The open window somebody means, also when its name was misheard."""
    said = name.strip()
    while (shorter := _WINDOW_WORDS.sub("", said)) != said and shorter:
        said = shorter
    wanted = _normalize(ALIASES.get(_normalize(said), said))
    if not wanted:
        return None
    if wanted in ("browser", "web browser", "internet browser"):
        return next((w for w in windows if w.process in BROWSER_PROCESSES), None)
    for test in (
        lambda w: any(_normalize(n) == wanted for n in window_names(w)),
        lambda w: f" {wanted} " in f" {_normalize(w.title)} ",
    ):
        if found := next((w for w in windows if test(w)), None):
            return found
    result = names.best(said, ((w, window_names(w)) for w in windows), cutoff)
    return result[0] if result else None


_preferred: list[str] = []


def set_preferred_browser(key: str | None) -> None:
    _preferred[:] = [key] if key else []


def preferred_browser() -> str | None:
    """The browser in front, else the last one used, else Chrome if installed."""
    front = winapi.window_info(winapi.root_window(winapi.foreground_window()))
    for key, (exe, *_) in BROWSERS.items():
        if front.process == exe:
            return key
    if _preferred:
        return _preferred[0]
    installed = installed_browsers()
    return "chrome" if "chrome" in installed else (installed[0] if installed else None)


def focus_by_title(text: str, focus: bool = True) -> OpenResult:
    wanted = _normalize(text)
    windows = winapi.app_windows()
    window = next((w for w in windows if wanted and wanted in _normalize(f"{w.title} {w.process}")), None)
    window = window or find_window(text, windows)
    if window:
        if focus:
            winapi.focus_window(window.hwnd)
        return OpenResult(f'Switched to "{window.title}".', window.hwnd)
    titles = "; ".join(w.title for w in windows[:12])
    raise LookupError(f"No open window matches {text!r}. Open windows: {titles}")
