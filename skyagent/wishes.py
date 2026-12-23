"""Standing wishes that take effect: "always ask which profile", "use Outlook for email", "ask me before every action"."""

from __future__ import annotations

import re

from . import apps, names
from .browsers import pick
from .config import Settings

_BROWSER = "|".join(sorted({w for _, *said in apps.BROWSERS.values() for w in said if w != "google"} | set(apps.BROWSERS), key=len, reverse=True))
_START = r"(?:please |from now on,? |remember(?: that)?,? (?:to )?|i want you to |you should |i prefer to )*"
_NOT = r"(?:don'?t|do not|never|stop)"


def _full(pattern: str, text: str) -> re.Match[str] | None:
    return re.fullmatch(_START + pattern, text, re.IGNORECASE)


def change(text: str, settings: Settings) -> str | None:
    """Change the setting that is meant and say so; None if it is no such wish."""
    t = " ".join(text.replace("’", "'").split()).strip(" .!")
    if _full(rf"{_NOT} ask(?:ing)?(?: me)? .*\bprofile\b.*|(?:always )?(?:use|open)(?: \w+)?(?: with)? the last(?: used)? profile", t):
        settings.browser_profile = "last"
        return "From now on I open the browser profile that was used last."
    if _full(r"(?:always )?ask(?: me)? (?:which|for|about|what)\b.*\bprofile\b.*", t):
        settings.browser_profile = "ask"
        return "From now on I ask which browser profile you want."
    if m := _full(rf"always (?:use|open|start)(?: (?:{_BROWSER}|the browser))?(?: (?:with|in|as))?(?: (?:the|my))? (?P<n>[\w.' -]{{2,30}}?)(?: (?:browser )?profile| account)", t):
        known = [p for b in apps.installed_browsers() for p in names.profiles(b)]
        found = pick([m["n"]], known)
        if len({names.plain(p.name) for p in found}) != 1:
            return f"I find no single browser profile called “{m['n']}”, so I changed nothing."
        settings.browser_profile = found[0].name
        return f"From now on I open the profile “{found[0].name}”."
    if m := _full(rf"(?:always |i (?:always )?)?(?:use|open|prefer|like)(?: to use)? (?P<b>{_BROWSER})(?: browser)?(?: (?:as (?:my|the) (?:default |main |usual )?browser|for (?:browsing|the web|everything|websites|web pages)|always|by default))", t) or _full(rf"i (?:always )?prefer (?P<b>{_BROWSER})(?: browser)?", t):
        key = apps.browser_key(m["b"])
        if key is None or apps.browser_exe(key) is None:
            return f"{m['b'].title()} is not installed here, so I changed nothing."
        settings.preferred_browser = key
        apps.set_preferred_browser(key)
        return f"From now on I use {key.title()} when you do not name a browser."
    if m := _full(r"(?:always )?(?:use|write|open)(?: my)?(?: e-?mails?)?(?: in| with)? ?(?P<m>gmail|outlook) (?:for|as)(?: my| all| new| the)*(?: default)? (?:e-?mails?|mails?|mail (?:app|program))", t):
        settings.mail_service = m["m"].lower()
        return f"From now on I write emails in {m['m'].title()}."
    if m := _full(rf"(?P<no>{_NOT} )?(?:always )?ask(?:ing)?(?: me)? before (?:every|each|any)(?:thing| action| step| click)", t):
        settings.ask_before_every_action = not m["no"]
        return "I no longer ask before every action. Sending, deleting and paying still wait for you." if m["no"] else "From now on I ask before every action."
    if m := _full(rf"(?P<no>{_NOT} )?(?:always )?(?:speak(?:ing)?|read(?:ing)?|say(?:ing)?)(?: (?:your|the|all))? (?:replies|answers)(?: (?:out loud|aloud|loudly))?", t):
        settings.speak_replies = not m["no"]
        return "I will be quiet and only write." if m["no"] else "From now on I also speak my answers."
    return None
