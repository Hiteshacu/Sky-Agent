"""Browsers: which profile is meant, and staying in the window that was chosen.

"Open Chrome" can mean several people's Chrome, so the user is asked (Settings → Browser profile). What follows,
"open Gmail" or "in a new tab open WhatsApp", stays in that window and with that profile, whatever other
browser windows are open.
"""

from __future__ import annotations

import re
import time
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from . import apps, inputs, instant, modes, names, onpage, screen, winapi
from .fields import chosen
from .safety import Declined, Instead, Unverified

if TYPE_CHECKING:
    from typing import Any as _Base  # the agent, whose methods are used here

    from .inputs import Control
else:
    _Base = object

SHOWN = 8  # profiles with a number in the question
UNLOCK_SECONDS = 60.0  # how long a locked profile is waited for
_NO = re.compile(r"\W*(?:no|none|neither|nothing|cancel|stop|never ?mind|nahi)\b", re.IGNORECASE)
_AROUND = re.compile(r"^(?:(?:please|ok|okay|open|click|choose|select|pick|use|go to|start|launch|on|with|in|as|the|my|it is|it's|i mean)\s+)+|\s+(?:profile|account|user|one|please)$", re.IGNORECASE)
_EMPTY = re.compile(r"\W*new (?:private |incognito |inprivate )?tab\b|\W*(?:start page|speed dial|about:blank|untitled)\b", re.IGNORECASE)
_LOCKED = re.compile(r"\b(?:browser|profile|app|window) (?:is )?lock(?:ed)?\b|\benter (?:your )?(?:password|pin|passcode) to (?:unlock|open|continue)", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class Chosen:
    """The browser window the work is in."""

    window: int
    browser: str
    profile: str  # its folder; "" if the window does not say


def label(place: names.Place, all_of_them: Sequence[names.Place]) -> str:
    """What a profile is called in a question; two of the same name are told apart by their accounts."""
    def called(p: names.Place) -> str:
        return p.also[0] if p.also and names._NAMELESS.fullmatch(p.name) else p.name

    def longer(p: names.Place) -> str:
        return f"{called(p)} ({p.also[-1]})" if p.also and p.also[-1] != called(p) else called(p)

    others = [p for p in all_of_them if p is not place]
    for name in (called, longer):
        if not any(names.plain(name(p)) == names.plain(name(place)) for p in others):
            return name(place)
    return f"{longer(place)} [{place.target}]"


def pick(answers: Sequence[str], profiles: Sequence[names.Place], numbered: int = 99) -> list[names.Place]:
    """The profiles an answer can mean, by name or number: one if it is clear, several if they sound alike.
    ``numbered``: so many of them were shown with a number; the others can only be named."""
    shown = min(numbered, len(profiles))
    best: list[tuple[float, names.Place]] = []
    for answer in answers:
        if not profiles:
            return []
        said = answer.strip(" .,!?\"“”")
        while (shorter := _AROUND.sub("", said)) != said and shorter:
            said = shorter
        if n := chosen(answer, shown) or chosen(said, shown):
            return [profiles[n - 1]]
        exact = [p for p in profiles if names.plain(answer) == names.plain(label(p, profiles))] or [p for p in profiles if names.plain(said) == names.plain(p.name)]
        if exact:
            return exact
        scored = [(max(names.likeness(said, n) for n in p.names), p) for p in profiles]
        if not best or max(s for s, _ in scored) > max(s for s, _ in best):
            best = scored
    top = max((s for s, _ in best), default=0.0)
    return [p for s, p in best if s >= 0.6 and top - s < 0.07]


def exact_profiles(name: str) -> list[names.Place]:
    """Prefer the profile's displayed name to account aliases and approximate shortcuts."""
    key = names.plain(name)
    if not key or apps.browser_key(name) or apps.site_name(name) or key in apps.BUILTINS or key in apps.ALIASES:
        return []
    found = [p for b in names.USER_DATA for p in names.profiles(b) if any(key == names.plain(n) for n in p.names)]
    return [p for p in found if names.plain(p.name) == key] or found


class Browsers(_Base):
    """Mixed into the agent."""

    _opened: int

    def _start_browsers(self) -> None:
        self._chosen: Chosen | None = None
        self._minimized_browser: winapi.WindowInfo | None = None
        self._apart = False  # new pages get a window of their own: for what runs beside a longer job

    def _do_restore_browser(self, args: dict[str, Any], context: Any, control: Control) -> str:
        target = self._minimized_browser
        if not target or not any((w.hwnd, w.pid, w.process) == (target.hwnd, target.pid, target.process) for w in self._windows()):
            raise RuntimeError("I cannot find the browser window I minimized. Say the browser or profile name.")
        control.checkpoint()
        if not winapi.focus_window(target.hwnd, timeout=1.5):
            raise RuntimeError("I could not restore that browser window.")
        self._opened = target.hwnd
        return "restored the same browser window"

    # ----------------------------------------------------------- which window

    def _browser_here(self) -> Chosen | None:
        """The browser window in front, else the one that was chosen last, if it is still there."""
        for hwnd in (winapi.root_window(winapi.foreground_window()), self.host.target_window()):
            if hwnd and not self.host.own_window(hwnd):
                process = winapi.window_info(hwnd).process
                if key := next((k for k, (exe, *_) in apps.BROWSERS.items() if exe == process), None):
                    self._chosen = Chosen(hwnd, key, apps.window_profile(hwnd, key))
                    return self._chosen
        if self._chosen and winapi.window_open(self._chosen.window):
            return self._chosen
        self._chosen = None
        return None

    def _remember_browser(self, hwnd: int | None, browser: str, profile: str = "") -> None:
        if hwnd:
            self._chosen = Chosen(hwnd, browser, profile or apps.window_profile(hwnd, browser))

    def _browser_windows(self, everywhere: bool = False) -> list[winapi.WindowInfo]:
        """The windows a tab is looked for in: only those of the chosen browser and profile, if there is one."""
        found = [w for w in self._windows() if w.process in apps.BROWSER_PROCESSES]
        here = self._browser_here()
        if here is None or everywhere:
            return found
        mine = [w for w in found if w.hwnd == here.window or w.process == apps.BROWSERS[here.browser][0] and here.profile and apps.window_profile(w.hwnd, here.browser) == here.profile]
        return sorted(mine, key=lambda w: w.hwnd != here.window)

    # ---------------------------------------------------------- which profile

    def _which_profile(self, browser: str) -> names.Place | None:
        """Ask which profile is meant. None: there is only one, or the user does not want to be asked."""
        profiles = names.profiles(browser)
        wish = self.settings.browser_profile.strip()
        if len(profiles) < 2 or self.mode != modes.DRIVE or wish.lower() == "last":
            return None
        if wish and wish.lower() != "ask" and len(always := pick([wish], profiles)) == 1:
            return always[0]
        return self._ask_profile(browser)

    def _ask_profile(self, browser: str, first: str = "") -> names.Place | None:
        profiles = names.profiles(browser)
        if len(profiles) < 2:
            return None
        running = {apps.window_profile(w.hwnd, browser) for w in self._windows() if w.process == apps.BROWSERS[browser][0]}
        offered = profiles  # the one used last comes first
        for _ in range(3):
            lines = "\n".join(f"{i}. {label(p, profiles)}{' (open)' if p.target in running else ''}" for i, p in enumerate(offered[:SHOWN], 1))
            more = f"\nand {len(offered) - SHOWN} more: say the name" if len(offered) > SHOWN else ""
            answer = self.host.ask(f"{first}Which {browser.title()} profile?\n{lines}{more}\nSay its name or number.") or ""
            if other := instant.instead(answer, self._is_work, True):
                raise Instead(other)  # something else is wanted now
            if not answer or _NO.match(answer):
                raise Declined(f"All right, I did not open {browser.title()}.", final=True)
            found = pick([answer, *self.also_heard], offered, SHOWN)
            if len(found) == 1:
                return found[0]
            offered = found or offered
        raise Declined("I did not get which profile you mean, so I opened nothing.", final=True)

    def _open_browser(self, browser: str, new_window: bool, control: Control) -> str | None:
        """Open a browser with the profile the user chooses; None if there is nothing to choose."""
        place = self._which_profile(browser)
        if place is None:  # one profile, or the one used last: apps.py opens it without the browser's own list of people
            return None
        control.checkpoint()
        return str(self._open_place(place, new_window, control))

    def _do_open_profile(self, args: dict[str, Any], _: Any, control: Control) -> str:
        """A browser profile: "open Chrome with Hitesh". A profile's name is matched by its sound too."""
        control.checkpoint()
        name, browser = str(args.get("name") or ""), str(args.get("browser") or "")
        # The cached desktop index may predate a new or renamed profile. Each recogniser may have heard the name in its own way.
        said = [name, *(str(c.args["name"]) for t in self.also_heard for c in instant.parse(t) or () if c.action == "open_profile" and c.args["name"] != name)]
        here = self._browser_here() if not browser else None
        usual = browser or (here.browser if here else apps.preferred_browser() or "chrome")
        several = pick(said, names.profiles(browser)) if browser else exact_profiles(name) or pick(said, names.profiles(usual))
        if len(several) == 1:
            return str(self._open_place(several[0], bool(args.get("new_window")), control))
        if len(several) > 1:
            answer = self.host.ask("Which one?\n" + "\n".join(f"{i}. {label(p, several)}" for i, p in enumerate(several, 1)) + "\nSay the number.") or ""
            if not answer or _NO.match(answer) or len(one := pick([answer], several)) != 1:
                raise Declined("I opened nothing.", final=True)
            return str(self._open_place(one[0], bool(args.get("new_window")), control))
        found = apps.places.find(name, 0.74, browser, ("profile",)) if not browser else None
        if found is None:  # a name that was misheard: the real ones are shown, and one word is enough
            if self.mode != modes.DRIVE or not (place := self._ask_profile(usual, f"I find no {usual.title()} profile called “{name}”. ")):
                raise LookupError(f"no {browser.title() or 'browser'} profile is called {name!r}")
            return str(self._open_place(place, bool(args.get("new_window")), control))
        return str(self._open_place(found[0], bool(args.get("new_window")), control))

    def _do_choose_profile(self, args: dict[str, Any], _: Any, control: Control) -> str:
        """"Switch the profile"."""
        here = self._browser_here()
        browser = str(args.get("browser") or "") or (here.browser if here else apps.preferred_browser() or "chrome")
        wish, self.settings.browser_profile = self.settings.browser_profile, "ask"
        try:
            done = self._open_browser(browser, False, control)
        finally:
            self.settings.browser_profile = wish
        if done is None:
            raise LookupError(f"{browser.title()} has only one profile")
        return done

    # ---------------------------------------------------------------- locked

    def _is_locked(self, hwnd: int) -> bool:
        try:
            now = screen.observe(hwnd, settle_browser=False)
        except (OSError, RuntimeError):
            return False
        return any(e.password for e in now.elements) or bool(_LOCKED.search(f"{now.window.title}\n{now.page_text[:600]}"))

    def _locked(self, control: Control) -> str:
        """What stands between "opened" and ready: no window yet, or it wants its password first. That is waited for."""
        window = self._opened
        if not window:
            return " I do not see its window yet"
        if not self._is_locked(window):
            return ""
        self.host.status("It is locked. Please type your password yourself; I wait", "waiting")
        deadline = time.monotonic() + UNLOCK_SECONDS
        while time.monotonic() < deadline:
            control.sleep(1.0)
            if not winapi.window_open(window):
                front = winapi.root_window(winapi.foreground_window())  # some lock screens are a window of their own
                if not front or winapi.window_pid(front) != winapi.window_pid(window) and winapi.window_info(front).process not in apps.BROWSER_PROCESSES:
                    raise Unverified("The locked window was closed, so I stopped there")
                window = self._opened = self._expected = front
            if not self._is_locked(window):
                return " You unlocked it, so it is ready"
        raise Unverified("It is still locked and waits for your password. Please type it yourself, then tell me what to do")

    # ------------------------------------------------------------ pages and tabs

    def _open_page(self, url: str, browser: str | None, control: Control) -> apps.OpenResult:
        """Open an address in one new tab of the chosen window. Without a window the user is asked for the profile."""
        here = self._browser_here()
        browser = browser or (here.browser if here else apps.preferred_browser())
        profile = ""
        if here and here.browser == browser:
            profile = here.profile
            winapi.focus_window(here.window, timeout=1.5)  # a new tab opens in the window used last
        elif browser and not any(w.process == apps.BROWSERS[browser][0] for w in self._windows()):
            place = self._which_profile(browser)
            profile = place.target if place else ""
        control.checkpoint()
        result = apps.open_url(url, browser, profile=profile, **({"apart": True} if self._apart else {}))
        self._named_site = onpage.site_of(url)
        if browser:
            self._remember_browser(result.hwnd, browser, profile)
        return result

    def _do_open_url(self, args: dict[str, Any], _: Any, control: Control) -> str:
        control.checkpoint()
        result = self._open_page(str(args.get("url") or ""), args.get("browser"), control)
        self._opened = result.hwnd or 0
        control.sleep(1.2)
        return result.message

    def _do_web_search(self, args: dict[str, Any], _: Any, control: Control) -> str:
        query = str(args.get("query") or "").strip()
        if not query:
            raise ValueError("Search for what?")
        result = self._open_page(apps.search_url(query), args.get("browser"), control)
        self._opened = result.hwnd or 0
        control.sleep(1.2)
        where = f" in {self._chosen.browser.title()}" if self._chosen else ""
        return f'Searched Google for "{query}"{where}.'

    def _do_open_tab(self, args: dict[str, Any], _: Any, control: Control) -> str:
        """"In a new tab open WhatsApp": one tab, in the chosen window, and it is waited for."""
        name = str(args.get("name") or "").strip()
        site = apps.site_name(name)
        try:
            url = apps.WEB_APPS[site] if site else apps.normalize_url(name)
        except ValueError:
            url = apps.search_url(name)
        called = apps.SITE_TITLES.get(site, site.title()) if site else name
        here = self._browser_here()
        wanted = str(args.get("browser") or "")
        if here and not self._apart and wanted in ("", here.browser) and _EMPTY.match(winapi.window_text(here.window)):
            # An empty tab is open already: that is the new tab.
            if not winapi.focus_window(here.window, timeout=1.5):
                raise RuntimeError("the browser did not come to the front")
            self._expected = here.window
            inputs.press("ctrl+l", control)
            control.sleep(0.12)
            if self._focus(self._observe()) != "address":
                raise LookupError("the cursor did not go into the address bar, so I opened nothing")
            inputs.type_text(url, control)
            inputs.press("delete", control)  # the browser's own guess behind the words
            inputs.press("enter", control)
            hwnd = here.window
        else:
            hwnd = self._open_page(url, wanted or None, control).hwnd or 0
        self._opened = self._expected = hwnd
        if not hwnd:
            raise Unverified(f"I opened {called}, but I do not see the browser window yet")
        deadline = time.monotonic() + 12
        while time.monotonic() < deadline:
            title = winapi.window_text(hwnd)
            if title and not _EMPTY.match(title) and not re.match(r"\W*(?:loading|https?:|www\.|[\w-]+\.[\w.-]+/)", title, re.IGNORECASE):
                break
            control.sleep(0.2)
        else:
            raise Unverified(f"The browser has not shown a loaded page for {called}.")
        return f"opened {called} in a new tab" if url != apps.search_url(name) else f"searched for “{name}” in a new tab"

    def _switch_to_tab(self, name: str, control: Control, everywhere: bool = False) -> bool:
        """Click the browser tab of a known site if one is open in the chosen browser and profile."""
        site = apps.site_name(name)
        if not site or self._apart:
            return False
        pattern = re.compile(rf"{re.escape(site)}\b", re.IGNORECASE)
        for window in self._browser_windows(everywhere):
            for element in screen.observe(window.hwnd).elements:
                # Only a title that starts with the site ("(12) WhatsApp"), not a page about it.
                if element.kind == "tab" and pattern.match(re.sub(r"^\(\d+\)\s*", "", element.name)):
                    try:
                        self._to_tab(window.hwnd, element, control)
                    except RuntimeError:
                        return False
                    self._remember_browser(window.hwnd, next(k for k, (exe, *_) in apps.BROWSERS.items() if exe == window.process))
                    return True
        return False

    def _find_tab(self, name: str, windows: Sequence[winapi.WindowInfo]) -> tuple[int, screen.Element] | None:
        tabs = []
        for window in windows:
            if not winapi.user32.IsIconic(window.hwnd):
                tabs += [((window.hwnd, e), [e.name, *re.split(r" [-|–·:] ", e.name)]) for e in screen.observe(window.hwnd).elements if e.kind == "tab" and e.name]
        said = names.plain(name)
        if found := next((t for t, titles in tabs if f" {said} " in f" {names.plain(titles[0])} "), None):
            return found
        heard = names.best(name, tabs, 0.76)
        return heard[0] if heard else None

    def _do_tab(self, args: dict[str, Any], context: Any, control: Control) -> str:
        """Go to an open browser tab by what its title says: in the chosen window, elsewhere only after a question."""
        name = str(args.get("name") or "").strip()
        if args.get("current_only"):
            return self._existing_tab(name, control)
        if self._switch_to_tab(name, control):
            return f"went to the {name} tab"
        near = self._browser_windows()
        if found := self._find_tab(name, near):
            return str(self._to_tab(*found, control))
        others = [w for w in self._browser_windows(everywhere=True) if w.hwnd not in {n.hwnd for n in near}]
        if others and (found := self._find_tab(name, others)):
            answer = self.host.ask(f"“{found[1].name[:50]}” is open in another browser window. Shall I go there?") or ""
            if not re.match(r"\W*(?:yes|yeah|yep|ok|okay|sure|haan|go|do it)\b", answer, re.IGNORECASE):
                raise Declined("I stayed here.", final=True)
            return str(self._to_tab(*found, control))
        return str(self._no_such_tab(name, control))  # many apps have tabs of their own

    def _existing_tab(self, name: str, control: Control) -> str:
        """'Older tabs in this browser ... called X' never opens a site or changes profiles."""
        seen = self._observe()
        if seen.window.process not in screen.BROWSER_PROCESSES:
            raise LookupError("Bring the browser with the tab you want to the front.")
        tabs = [e for e in seen.elements if e.kind == "tab" and e.name and not e.selected]
        if not tabs:
            raise LookupError("I cannot see another open tab in this window.")
        if not name:
            shown = "\n".join(f"{i}. {e.name[:55]}" for i, e in enumerate(tabs[:8], 1))
            name = self.host.ask(f"Which open tab in this window? Say its name or number.\n{shown}") or ""
            if not name or _NO.match(name):
                raise Declined("I stayed on this tab.", final=True)
        name = re.sub(r"^(?:a )?(?:called|call|named)(?: as| is)?\s+", "", name.strip(" .!?"), flags=re.IGNORECASE)
        key = re.sub(r"[\W_]", "", name.casefold())
        number = chosen(name, min(len(tabs), 8))
        matches = [tabs[number - 1]] if number else [
            e for e in tabs if len(key) >= 2 and key in re.sub(r"[\W_]", "", e.name.casefold())]
        if not matches:
            raise LookupError("No open tab in this window matches that name.")
        tab = matches[0] if len(matches) == 1 else self._which(matches, name, seen)
        self._ensure_target()
        current = self._observe()
        if current.window.hwnd != seen.window.hwnd:
            raise LookupError("The browser changed. I stayed on the current tab.")
        return str(self._to_tab(current.window.hwnd, self._still_there(tab, current, seen), control))

    def _do_which_browser(self, _: dict[str, Any], __: Any, control: Control) -> str:
        installed = [k.title() for k in apps.installed_browsers()]
        answer = self.host.ask(f"Which browser: {', '.join(installed[:-1])} or {installed[-1]}?" if len(installed) > 1 else "Which browser?")
        words = re.findall(r"\w+", (answer or "").lower())
        key = next((k for k in (apps.browser_key(w) for w in words) if k), None)
        if key is None:
            raise Declined("No browser was chosen.", final=True)
        return str(self._do_open_app({"name": key}, None, control))
