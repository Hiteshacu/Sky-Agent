"""Decide which actions need the user's review before they happen."""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import IntEnum

from .screen import BROWSER_PROCESSES, Element, Observation


class Level(IntEnum):
    NONE = 0
    COUNTDOWN = 1  # goes ahead after a short countdown unless cancelled (sending)
    ALLOW = 2  # needs an explicit Allow (deleting, paying, account changes)
    REFUSE = 3  # never done by the agent (typing passwords)


@dataclass(frozen=True, slots=True)
class Risk:
    level: Level
    reason: str = ""


SAFE = Risk(Level.NONE)


class Unverified(RuntimeError):
    """It was tried, but it cannot be seen that it worked. Never reported as done, never tried a second time."""


class Instead(Exception):
    """The answer to a question was a new instruction: that is done, and the question is over."""

    def __init__(self, words: str) -> None:
        super().__init__(words)
        self.words = words


class Declined(Exception):
    """The user said no, or it is something that is never done. ``final``: the whole task ends here."""

    def __init__(self, message: str, final: bool) -> None:
        super().__init__(message)
        self.final = final


_SEND = re.compile(
    r"\b(send|post|publish|reply|tweet|comment|share|submit|forward|invite|upload|"
    r"announce|broadcast|schedule send|(?:hand|turn) (?:it )?in|"
    r"(?:finish|end|complete|close|finali[sz]e) (?:(?:the|my|your|this|and) )*(?:quiz|test|exam\w*|assessment|attempt|paper|survey|assignment|homework))\b",  # this hands it in, whatever it is called
    re.IGNORECASE,
)
_DANGER = re.compile(
    r"\b(delete|remove|erase|discard|trash|uninstall|pay|payment|buy|purchase|order|"
    r"checkout|check out|transfer|withdraw|donate|subscribe|unsubscribe|sign out|log ?out|"
    r"deactivate|close account|reset|format|empty|block|accept|agree|install|"
    r"confirm|authorize|approve|permanently)\b|\breport\b(?!$)|(?:^|\b(?:a|the|this|and|or|to|file|abuse) )report$|"  # not "Stock Report"
    r"\b(?:finish|complete|submit|request|proceed with|continue with) (?:the |my |your )?cancell?ation\b|^\W*yes\W+(?:please )?cancel\b|"  # a plain "Cancel" only closes a window
    r"^\W*(?:cancel|end|stop|terminate) (?:(?:the|my|your|this|entire|whole) )*(?:\w+ )?(?:membership|subscription|plan|policy|contract|booking|reservation|appointment|order|tickets?|trip|flight|ride|class|event|meeting)\b",
    re.IGNORECASE,
)
_SEARCH_FIELD = re.compile(
    r"search|address|url|find|filter|query|location|omnibox|go to|lookup|zoeken|खोज", re.IGNORECASE
)
_SOMEONES_ADDRESS = re.compile(  # a line of a form, where Enter may hand the form in
    r"\b(?:e-?mail|street|home|house|postal|postcode|delivery|shipping|billing|mailing|work|office|business|permanent|current|present|full|your|company|residential) address\b|\baddress (?:line|\d)", re.IGNORECASE)
_COMPOSER = re.compile(
    r"message|reply|comment|type a|write|compose|post|tweet|chat|caption|status|send|prompt|\bask\b|follow[- ]?up|how can i help",
    re.IGNORECASE,
)
_MESSAGING_APPS = frozenset(
    {"whatsapp.exe", "telegram.exe", "slack.exe", "teams.exe", "ms-teams.exe", "discord.exe",
     "signal.exe", "outlook.exe", "olk.exe", "thunderbird.exe", "skype.exe", "zoom.exe"}
)  # fmt: skip
_CODE_OR_TEXT_APPS = frozenset(
    {"notepad.exe", "code.exe", "winword.exe", "wordpad.exe", "notepad++.exe", "devenv.exe"}
)
_TERMINALS = frozenset(
    {"windowsterminal.exe", "cmd.exe", "powershell.exe", "pwsh.exe", "conhost.exe", "openconsole.exe",
     "wsl.exe", "bash.exe", "mintty.exe", "alacritty.exe", "wezterm-gui.exe", "putty.exe"}
)  # fmt: skip
# Never typed into a terminal, whoever asks: too easy to lose everything over one misheard word.
_DANGEROUS_SHELL = re.compile(
    r"\brm\s+-\w*[rf]|\b(?:rd|rmdir)\s+/s|\b(?:del|erase)\s+/[sfq]|\bformat\s+[a-z]:|\bdiskpart\b|\bmkfs|\bdd\s+if="
    r"|remove-item\b.*-(?:recurse|force)|\breg\s+delete|\bbcdedit\b|\bvssadmin\b|\bcipher\s+/w|\btakeown\b"
    r"|-enc(?:odedcommand)?\b|\b(?:iwr|irm|invoke-webrequest|invoke-restmethod|curl|wget)\b.*\|"
    r"|\biex\b|invoke-expression|\bnet\s+user\b|set-mppreference|:\(\)\s*\{",
    re.IGNORECASE,
)
_KEY_RISKS = {
    "shift+delete": Risk(Level.ALLOW, "permanently deletes the selection"),
    "alt+f4": Risk(Level.COUNTDOWN, "closes the window (unsaved work may be lost)"),
    "ctrl+enter": Risk(Level.COUNTDOWN, "often sends or submits"),
    "ctrl+w": Risk(Level.COUNTDOWN, "closes the tab or document"),
    "ctrl+f4": Risk(Level.COUNTDOWN, "closes the tab or document"),
    "ctrl+shift+w": Risk(Level.COUNTDOWN, "closes the window with all its tabs"),
    "alt+enter": Risk(Level.COUNTDOWN, "often sends or submits"),
    "ctrl+shift+delete": Risk(Level.ALLOW, "opens clearing of browsing data"),
}


# Boxes for codes, cards and other secrets are often ordinary text boxes. "PIN code" is also a postcode, so it is not here.
_SECRET = re.compile(
    r"\bo\W?t\W?p\b|one[- ]?time (?:pass|code|pin)|(?:verification|security|authenticat\w+|auth|confirmation|access|login|log-in|sign-in|sms|backup|recovery|unlock|[2-6][- ]step|two[- ]factor|2fa|mfa) ?(?:code|key|pin|phrase)"
    r"|\d[- ]digit (?:code|pin)|code (?:we )?(?:sent|from your)|enter (?:the |your )?code\b|\b(?:otp|digit|character) ?\d\b|pass ?(?:word|code|phrase|key)\b|\b(?:cvv|cvc|cvn|csc)\d?\b"
    r"|\b(?:card|account|iban|aadhaa?r|passport|social security|ssn|cc)[- _]?(?:number|num|no|#)|\b(?:cardnumber|cc-?(?:number|csc|exp)|ssn|aadhaa?r|iban)\b|\b(?:credit|debit) card\b|\bcard (?:expiry|expiration|verification)"
    r"|\b(?:upi|atm|m|t|card|security|enter|your|new|confirm|current|old)[- ]?pin\b(?! ?code)|^\W*pin\W*$|(?:seed|recovery) (?:phrase|words)|(?:private|secret|api|licen[cs]e) key|client secret|access token|पासवर्ड",
    re.IGNORECASE,
)
_WORDS_FOR_PEOPLE = re.compile(r"^(?:type|write|send|add) (?:a |your )?(?:message|reply|comment)|^(?:message|reply|comment|search|chat)\b", re.IGNORECASE)


def _label(element: Element | None) -> str:
    if element is None:
        return ""
    return f"{element.name} {element.automation_id}".strip()


def is_search_field(field: Element) -> bool:
    if _SOMEONES_ADDRESS.search(field.name) and not re.search(r"search|find|filter|look ?up", field.name, re.IGNORECASE):
        return False
    return bool(_SEARCH_FIELD.search(f"{field.name} {field.automation_id} {field.class_name}"))


def is_composer(field: Element) -> bool:
    return bool(_COMPOSER.search(f"{field.name} {field.automation_id}"))


def for_click(element: Element | None) -> Risk:
    label = _label(element)
    if not label:
        return SAFE
    if _DANGER.search(label):
        return Risk(Level.ALLOW, f'clicks "{element.name or label}"')  # type: ignore[union-attr]
    if _SEND.search(label) and not (element is not None and element.kind in ("checkbox", "radio")):  # ticking "Send receipt" sends nothing
        return Risk(Level.COUNTDOWN, f'clicks "{element.name or label}"')  # type: ignore[union-attr]
    return SAFE


_SORT_OF_POST = re.compile(r"\W*(?:(?:new|create|add|make|a|upload) )*(?:(?:photo|video|text|image) )?(?:post|tweet|upload)(?: (?:an? )?(?:photos?|videos?|files?|images?|pictures?|media)(?:/videos?)?)?\W*", re.IGNORECASE)


_BEGINS_A_TEXT = re.compile(r"\W*(?:reply(?: to)?(?: all| everyone)?|answer|respond|forward|write (?:a )?(?:reply|comment|review)|(?:add|leave) a (?:comment|review)|comment)\W*", re.IGNORECASE)


def begins_a_text(element: Element) -> bool:
    return bool(_BEGINS_A_TEXT.fullmatch(element.name.strip()))


def only_opens(element: Element, observation: Observation) -> bool:
    """"Post" in the menu "Create", beside "Story": nothing is written on this screen, so there is nothing that it could send.
    "Reply" above a mail that is only shown opens an empty answer."""
    if _BEGINS_A_TEXT.fullmatch(element.name.strip()):
        return not any((e.editable or e.kind == "edit") and not is_search_field(e) and (e.value or "").strip() and not re.match(r"https?:|www\.", e.value or "") for e in observation.elements)
    if not _SORT_OF_POST.fullmatch(element.name.strip()):
        return False
    return not any((e.editable or e.kind == "edit") and not is_search_field(e) for e in observation.elements)


def for_enter(field: Element | None, observation: Observation) -> Risk:
    """Pressing Enter: harmless in search boxes and documents, a send in chats and forms."""
    process = observation.window.process
    if a_table(observation):
        return SAFE  # it only goes to the next cell
    if runs_commands(observation):
        return Risk(Level.ALLOW, "presses Enter, which runs the command")
    if field is not None:
        label = f"{field.name} {field.automation_id} {field.class_name}"
        if is_search_field(field):
            return SAFE
        if field.kind == "document" and process in _CODE_OR_TEXT_APPS:
            return SAFE
        if _COMPOSER.search(label) or process in _MESSAGING_APPS:
            return Risk(Level.COUNTDOWN, "presses Enter, which sends the message")
        if field.kind == "edit" and process not in BROWSER_PROCESSES and not any(e.kind in ("button", "splitbutton") and _SEND.search(_label(e)) for e in observation.elements):
            return SAFE  # a name, a title, a number in a program that has nothing to send
        if field.kind == "edit":
            return Risk(Level.COUNTDOWN, "presses Enter, which may submit the form")
        return SAFE
    if process in _MESSAGING_APPS:
        return Risk(Level.COUNTDOWN, "presses Enter, which may send a message")
    return SAFE


def terminal_input(field: Element | None) -> bool:
    """A terminal's text surface, never the menu, the panel tab or a source file."""
    if field is None or field.kind not in ("edit", "document", "custom"):
        return False
    return bool(re.search(r"\bxterm(?:-helper-textarea)?\b", field.class_name, re.IGNORECASE)
                or re.match(r"^(?:integrated )?terminal(?: input| buffer| text area| prompt)?(?:$|[,:\s]+(?:press|use|accessibility|powershell|cmd|bash|zsh|pwsh)\b)",
                            field.name.strip(), re.IGNORECASE))


_CELL = re.compile(r"\W*[A-Z]{1,2}[1-9]\d{0,4}\b")


def a_table(observation: Observation) -> bool:
    """A spreadsheet: cells called A1, B1, A2 and so on."""
    return sum(e.kind in ("dataitem", "cell") and bool(_CELL.match(e.name)) for e in observation.elements) >= 6


def runs_commands(observation: Observation) -> bool:
    """A terminal, or the Win+R box."""
    window = observation.window
    return (window.process in _TERMINALS or (window.process == "explorer.exe" and window.title == "Run")
            or terminal_input(observation.focused))


def is_secret(field: Element, observation: Observation | None = None) -> bool:
    """A box for a password, a one-time code, a PIN or a card number."""
    if field.password:
        return True
    label = " ".join(field.name.split()) or _text_beside(field, observation)
    if _WORDS_FOR_PEOPLE.match(label):
        return False  # "Message to the OTP team"
    return bool(_SECRET.search(label) or _SECRET.search(field.near) or _SECRET.search(re.sub(r"[-_.]+|(?<=[a-z])(?=[A-Z])", " ", field.automation_id)))


def _text_beside(field: Element, observation: Observation | None) -> str:
    """The words on the left of a box without a name, or right above it."""
    if observation is None:
        return ""
    r = field.rect
    near = [
        text for t, text in observation.texts
        if len(text) < 80 and (0 <= r.top - t.bottom < 40 and t.left < r.right and r.left - 40 < t.right or abs(t.center[1] - r.center[1]) < 14 and 0 <= r.left - t.right < 200)
    ]  # fmt: skip
    return " ".join(near[:3])


def for_typing(field: Element | None, text: str = "", observation: Observation | None = None) -> Risk:
    if field is not None and field.password:
        return Risk(Level.REFUSE, "Passwords are never typed by Sky Agent. Please type it yourself.")
    if field is not None and is_secret(field, observation):
        return Risk(Level.REFUSE, "Codes, PINs and card or account numbers are never typed by Sky Agent. Please type it yourself.")
    if terminal_input(field) or observation is not None and runs_commands(observation):
        if _DANGEROUS_SHELL.search(text):
            return Risk(Level.REFUSE, "That command could destroy data or weaken security, so Sky Agent does not type it.")
        if "\n" in text or "\r" in text:
            return Risk(Level.ALLOW, f'types and runs several commands: "{text[:300]}"')
    return SAFE


def breaks_would_send(field: Element | None, observation: Observation) -> bool:
    """In a chat box, a line break inside the text must not send half of it."""
    return for_enter(field, observation).level != Level.NONE


def for_keys(keys: str, focused: Element | None, observation: Observation) -> Risk:
    normalized = keys.lower().replace(" ", "")
    if normalized in ("enter", "return"):
        return for_enter(focused, observation)
    if normalized in _KEY_RISKS:
        return _KEY_RISKS[normalized]
    if normalized in ("delete", "del") and observation.window.process == "explorer.exe":
        return Risk(Level.ALLOW, "deletes the selected files")
    return SAFE


def strongest(*risks: Risk) -> Risk:
    return max(risks, key=lambda risk: risk.level)
