"""A customer's account: the free trial, the plans, paying and cancelling. Everything goes to our own server."""

from __future__ import annotations

import hashlib
import json
import time
import urllib.error
import urllib.request
import winreg
from typing import Any

from . import product
from .config import Settings


class AccountError(Exception):
    """Can be shown to the user as it is."""


class Unreachable(AccountError):
    """No internet, or the server is down: the customer cannot help it."""


DAYS_ALONE = 7  # so long the program goes on without reaching the server


def this_pc() -> str:
    """A code for this PC, the same after a new installation. It cannot be turned back into anything about the PC."""
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography", 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as place:
        number = str(winreg.QueryValueEx(place, "MachineGuid")[0])
    return hashlib.sha256(f"{product.NAME}|{number}".encode()).hexdigest()[:32]


def _ask(path: str, settings: Settings, body: dict[str, Any] | None = None) -> dict[str, Any]:
    headers = {"X-Sky-Device": settings.device_id or this_pc(), "Content-Type": "application/json", "User-Agent": f"SkyAgent/{product.VERSION}"}
    if settings.activation_key:
        headers["Authorization"] = f"Bearer {settings.activation_key}"
    request = urllib.request.Request(f"{product.SERVER}/v1/{path}", None if body is None else json.dumps(body).encode(), headers)
    try:
        with urllib.request.urlopen(request, timeout=30) as reply:
            data = json.loads(reply.read(100_000))
    except urllib.error.HTTPError as error:
        try:
            message = str(json.loads(error.read(10_000))["error"]["message"])
        except (ValueError, KeyError, TypeError):
            message = f"The server answered with error {error.code}."
        if error.code >= 500:
            raise Unreachable(message) from None
        raise AccountError(message) from None
    except (OSError, ValueError):
        raise Unreachable("The server cannot be reached. Please check your internet connection.") from None
    if not isinstance(data, dict):
        raise AccountError("The server gave an answer that makes no sense.")
    return data


def start_trial(settings: Settings) -> str:
    """The key of a free trial."""
    return str(_ask("trial", settings, {})["key"])


def status(settings: Settings) -> dict[str, Any]:
    return _ask("me", settings)


def may_run(settings: Settings) -> str:
    """"" while the plan is running, otherwise what the customer should know."""
    try:
        info = status(settings)
    except Unreachable as error:
        if time.time() - settings.plan_seen < DAYS_ALONE * 86400:
            return ""
        return f"I could not check your plan for {DAYS_ALONE} days. {error}"
    except AccountError as error:
        return str(error)
    if not info["days_left"]:
        return f"Your {info['plan']} has ended. Choose a plan under ⋯ → Settings → Account to go on."
    settings.plan_seen = time.time()
    settings.save()
    return ""


def describe(info: dict[str, Any]) -> str:
    days = info["days_left"]
    time_left = "ended" if not days else f"{days} day{'s' * (days != 1)} left" + (", then it renews" if info["renews"] else "")
    allowance = f" AI allowance left today: {info['left_today']:.0%}." if product.ONLINE_AI else ""
    return f"{str(info['plan']).title()}: {time_left}.{allowance}"


def payment_page(settings: Settings, plan: str) -> str:
    url = str(_ask("subscribe", settings, {"plan": plan})["url"])
    if not url.startswith("https://"):
        raise AccountError("The payment page could not be opened.")
    return url


def cancel(settings: Settings) -> None:
    _ask("cancel", settings, {})
