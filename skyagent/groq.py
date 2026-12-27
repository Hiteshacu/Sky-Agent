"""A small Groq API client (standard library only): chat with tools, and speech to text.

The same protocol also reaches the other free services in providers.py.

Built for the free tier: it remembers per-model cooldowns from 429 replies, waits
out short token-per-minute limits, and falls back to the next model for long ones.
"""

from __future__ import annotations

import io
import json
import queue
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import wave
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from . import product, providers, wire

BASE_URL = "https://api.groq.com/openai/v1"
# Groq's firewall rejects Python's default User-Agent with HTTP 403 (error 1010).
USER_AGENT = "SkyAgent/1.0 (Windows desktop assistant; Python)"
_DAILY = re.compile(r"per[\s_-]?day|daily", re.IGNORECASE)
_NO_BALANCE = re.compile(r"insufficient (?:balance|credit|fund)|no resource package", re.IGNORECASE)
_THOUGHTS = re.compile(r"^\s*(?:<think>)?.*?</think>\s*", re.DOTALL)  # some models put them in the answer
_TIMEOUTS = {"local": 300.0, "nvidia": 40.0}
HEDGE = 2.5  # seconds before a second service is asked the same question; the first answer counts
BROKEN = 600.0  # the same for one with server errors
QUICK = 12.0  # the user is waiting: a slower answer is not worth it, another model is asked
HANGING = 1800.0  # how long a model of another service that did not answer is left alone
MAX_SHORT_WAIT = 65.0  # research may wait this long: the per-minute budget refills by then
USER_WAITS = 8.0  # nobody sits and watches longer than this


_GARBLED = re.compile(r"tool call validation failed|parsing failed|failed_generation|did not call a tool", re.IGNORECASE)


class GroqError(RuntimeError):
    """A request failed for every model that was tried."""


class AuthError(GroqError):
    """The API key was rejected."""


class LimitReached(GroqError):
    """Every AI service that may be used is at its limit."""

    def __init__(self, seconds: float) -> None:
        when = f"in about {max(1, round(seconds / 60))} min" if seconds > 90 else f"in {round(seconds)} seconds"
        super().__init__(f"The AI limit is used up; it works again {when}. Opening, clicking, scrolling, searching, messages and emails work all the time.")
        self.seconds = seconds


@dataclass
class Usage:
    """Latest rate-limit numbers per model, from response headers."""

    remaining_requests: dict[str, int] = field(default_factory=dict)
    remaining_tokens: dict[str, int] = field(default_factory=dict)
    cooldown_until: dict[str, float] = field(default_factory=dict)
    used: dict[str, int] = field(default_factory=dict)  # requests to other services, which report no rest

    def summary(self) -> str:
        parts = []
        for model, left in sorted(self.remaining_requests.items()):
            parts.append(f"{model.split('/')[-1]}: {left} left today")
        for service, count in sorted(self.used.items()):
            parts.append(f"{providers.PROVIDERS[service].title}: {count} used")
        return ", ".join(parts)


def parse_wait(text: str | None) -> float | None:
    """Parse "30", "7.66s", "2m59.56s", "1h2m" or "... try again in 22m17.04s."."""
    text = (text or "").strip()
    if re.fullmatch(r"\d+(\.\d+)?", text):
        return float(text)
    match = re.search(r"(?:^|in\s+)((?:\d+(?:\.\d+)?(?:ms|[hms])\s*)+)", text, re.IGNORECASE)
    if not match:
        return None
    units = {"h": 3600.0, "m": 60.0, "s": 1.0, "ms": 0.001}
    return sum(
        float(n) * units[u] for n, u in re.findall(r"(\d+(?:\.\d+)?)(ms|[hms])", match[1].lower())
    )


@dataclass
class ChatReply:
    model: str
    content: str
    tool_calls: list[dict[str, Any]]
    raw: dict[str, Any]
    usage: dict[str, Any]


class Groq:
    def __init__(
        self,
        api_key: str,
        timeout: float = 60.0,
        on_wait: Callable[[str], object] | None = None,
        others: Mapping[str, str] | None = None,
        thinkers: Sequence[str] = (),
        device: str = "",
    ) -> None:
        self._key = (api_key or "").strip()
        self._others = {k: v.strip() for k, v in (others or {}).items() if v.strip()}
        self._device = device
        if not self._key and "sky" not in self._others:
            raise AuthError("No Groq API key. Set GROQ_API_KEY or add it in Settings.")
        # Who does research, writing and other text work: the other free services first,
        # so that Groq's small daily quota is left for working on the screen.
        self.thinkers = (*thinkers, "openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.8-27b")
        self.timeout = timeout
        self.on_wait = on_wait
        self.usage = Usage()
        self.refused: dict[str, str] = {}  # services that did not accept their key, and why
        self._lock = threading.Lock()
        self._overtaken = False  # the last race was won by the second service

    # ------------------------------------------------------------------ transport

    def _request(
        self, path: str, body: bytes, content_type: str, model: str, quick: bool = False
    ) -> tuple[dict[str, Any], Mapping[str, str]]:
        service, _ = providers.split(model)
        if service == "groq":
            base, key = BASE_URL, self._key
        else:
            base, key = providers.PROVIDERS[service].base, self._others.get(service, "none")
        extra = {"X-Sky-Device": self._device, "X-Sky-Version": product.VERSION} if service == "sky" else {}
        request = urllib.request.Request(
            base + path,
            data=body,
            headers={
                **extra,
                "Authorization": f"{'Token' if service == 'deepgram' else 'Bearer'} {key}",
                "Content-Type": content_type,
                "Accept": "application/json",
                "User-Agent": USER_AGENT,
            },
            method="POST",
        )
        # A model on this PC has to be loaded first and is slower.
        with _OPENER.open(request, timeout=QUICK if quick and service not in ("groq", "local") else _TIMEOUTS.get(service, self.timeout)) as response:
            headers = {k.lower(): v for k, v in response.headers.items()}
            data = json.loads(response.read())
        if service == "groq":
            self._record(model, headers)
        else:
            self.usage.used[service] = self.usage.used.get(service, 0) + 1
            if service != "deepgram" and "text" not in data and not data.get("choices"):  # OpenRouter reports some failures inside a normal reply
                raise OSError(str(data.get("error") or "empty reply")[:200])
        return data, headers

    def _record(self, model: str, headers: Mapping[str, str]) -> None:
        with self._lock:
            for header, target in (
                ("x-ratelimit-remaining-requests", self.usage.remaining_requests),
                ("x-ratelimit-remaining-tokens", self.usage.remaining_tokens),
            ):
                if headers.get(header, "").isdigit():
                    target[model] = int(headers[header])

    @staticmethod
    def _error_text(error: urllib.error.HTTPError) -> str:
        try:
            data = json.loads(error.read())
            data = data[0] if isinstance(data, list) else data  # Gemini wraps it in a list
            detail = data.get("error") or data  # NVIDIA and Deepgram write it at the top level
            message = detail if isinstance(detail, str) else next(
                (detail[k] for k in ("message", "err_msg", "detail", "title") if detail.get(k)), ""
            )
        except Exception:  # noqa: BLE001 - any unreadable body is just "no details".
            message = ""
        return " ".join(str(message).split())[:400]

    def _wait_for(self, error: urllib.error.HTTPError, message: str, service: str = "groq") -> float:
        headers = {k.lower(): v for k, v in error.headers.items()}
        if service != "groq" and _DAILY.search(message):
            return 6 * 3600.0
        for source in (headers.get("retry-after"), message):
            wait = parse_wait(source)
            if wait is not None:
                return wait
        bucket = "requests" if headers.get("x-ratelimit-remaining-requests") == "0" else "tokens"
        return parse_wait(headers.get(f"x-ratelimit-reset-{bucket}")) or 30.0

    def _with_fallback(
        self,
        models: Sequence[str],
        attempt: Callable[[str], tuple[dict[str, Any], Mapping[str, str]]],
        cancelled: Callable[[], bool] | None = None,
        quick: bool = False,
        longest: float | None = None,
    ) -> tuple[str, dict[str, Any]]:
        if "sky" in self._others and not all(m.startswith("sky:") for m in models):
            raise ValueError("a customer's request must go to the product's own server")
        failures: list[str] = []
        far = time.monotonic() + 3600
        candidates = [
            m for m in dict.fromkeys(models)
            if providers.split(m)[0] not in self.refused and self.usage.cooldown_until.get(m, 0) < far
        ] or list(models)[-1:]
        server_errors: dict[str, int] = {}
        garbled: set[str] = set()
        for _ in range(8 + 2 * len(candidates)):
            if not candidates:
                break
            if cancelled and cancelled():
                raise GroqError("Cancelled")
            # Each model has its own per-minute budget: use one that is not cooling down,
            # and only wait when every model is.
            now = time.monotonic()
            ready = [m for m in candidates if self.usage.cooldown_until.get(m, 0) <= now]
            if ready:
                model = ready[0]
            else:
                model = min(candidates, key=lambda m: self.usage.cooldown_until.get(m, 0))
                remaining = self.usage.cooldown_until.get(model, 0) - now
                if remaining > (longest if longest is not None else USER_WAITS if quick else MAX_SHORT_WAIT):
                    raise LimitReached(remaining)
                self._notify("One moment…")
                _sleep(remaining, cancelled)
                if cancelled and cancelled():
                    raise GroqError("Cancelled")
            try:
                data, _ = attempt(model)
                return model, data
            except urllib.error.HTTPError as error:
                message = self._error_text(error)
                service, _ = providers.split(model)
                if service == "sky" and (error.code < 500 and (error.code != 429 or _DAILY.search(message))):
                    raise (AuthError if error.code in (401, 403) else GroqError)(message or "The service refused the request.") from error
                no_money = bool(_NO_BALANCE.search(message))  # Z.ai reports it as a 429
                if service != "groq" and (no_money or error.code != 429 and error.code < 500):
                    if no_money or error.code in (401, 402, 403) or "api key" in message.lower():
                        # This service refuses the key: leave it out for the rest of the session.
                        candidates = [m for m in candidates if providers.split(m)[0] != service]
                        self.refused[service] = message or f"HTTP {error.code}"
                    else:
                        candidates.remove(model)
                    if error.code == 404:
                        self.usage.cooldown_until[model] = now + 86_400  # not offered any more
                    failures.append(f"{model}: HTTP {error.code} {message[:160]}")
                    continue
                if error.code == 401:
                    raise AuthError(f"Groq rejected the API key: {message}") from error
                if error.code == 429:
                    wait = self._wait_for(error, message, service)
                    self.usage.cooldown_until[model] = time.monotonic() + wait
                    if wait > 3600:
                        candidates.remove(model)
                        failures.append(f"{model}: daily limit reached")
                    continue
                if error.code in (500, 502, 503, 504, 498):
                    server_errors[model] = server_errors.get(model, 0) + 1
                    if server_errors[model] >= 2:
                        candidates.remove(model)
                        failures.append(f"{model}: server error {error.code}")
                        if service != "groq":
                            self.usage.cooldown_until[model] = time.monotonic() + BROKEN
                            continue
                    _sleep(1.0, cancelled)
                    continue
                if error.code == 400 and _GARBLED.search(message) and model not in garbled:
                    garbled.add(model)  # the model wrote a broken tool call: ask it once more
                    continue
                failures.append(f"{model}: HTTP {error.code} {message}")
                candidates.remove(model)
            except (TimeoutError, urllib.error.URLError, OSError) as error:
                reason = getattr(error, "reason", error)
                failures.append(f"{model}: network problem ({reason})")
                if providers.split(model)[0] not in ("groq", "local") and "timed out" in str(reason):
                    self.usage.cooldown_until[model] = time.monotonic() + (90.0 if quick else HANGING)
                candidates.remove(model)
        raise GroqError("The AI services could not answer. " + "; ".join(failures))

    def _race(
        self,
        models: Sequence[str],
        attempt: Callable[[str], tuple[dict[str, Any], Mapping[str, str]]],
        cancelled: Callable[[], bool] | None,
        hedge: float,
    ) -> tuple[str, dict[str, Any]]:
        """Ask the first service; if it is slow or fails, ask the next one too and take the first answer."""
        first = providers.split(models[0])[0] == "groq"
        groups = [[m for m in models if (providers.split(m)[0] == "groq") == side] for side in (first, not first)]
        if not groups[1] or "sky" in self._others or "local" in self._others:
            return self._with_fallback(models, attempt, cancelled, True)
        answers: queue.Queue[tuple[str, dict[str, Any]] | Exception] = queue.Queue()
        over = threading.Event()

        def ask(group: list[str]) -> None:
            try:
                answers.put(self._with_fallback(group, attempt, over.is_set, True, 1.0))
            except Exception as error:  # noqa: BLE001 - handed to the thread that waits
                answers.put(error)

        started, waiting, failed = time.monotonic(), 0, []
        if self._overtaken:
            hedge = min(hedge, 1.0)  # it was too slow a moment ago: do not wait for it that long again
        try:
            while groups or waiting:
                if groups and (not waiting or time.monotonic() - started >= hedge):
                    threading.Thread(target=ask, args=(groups.pop(0),), name="sky-ask", daemon=True).start()
                    waiting += 1
                if cancelled and cancelled():
                    raise GroqError("Cancelled")
                try:
                    answer = answers.get(timeout=0.05)
                except queue.Empty:
                    continue
                if not isinstance(answer, Exception):
                    self._overtaken = (providers.split(answer[0])[0] == "groq") != first
                    return answer
                waiting -= 1
                failed.append(answer)
        finally:
            over.set()
        if auth := next((e for e in failed if isinstance(e, AuthError)), None):
            raise auth
        # Every service is at its limit this moment: now waiting is all that is left.
        return self._with_fallback(models, attempt, cancelled, True)

    def _notify(self, message: str) -> None:
        if self.on_wait:
            self.on_wait(message)

    # ----------------------------------------------------------------------- chat

    def chat(
        self,
        models: Sequence[str],
        messages: Sequence[Mapping[str, Any]],
        tools: Sequence[Mapping[str, Any]] | None = None,
        max_tokens: int = 1024,
        temperature: float = 0.2,
        tool_choice: str | None = None,
        cancelled: Callable[[], bool] | None = None,
        extra: Mapping[str, Any] | None = None,
        quick: bool = False,
        hedge: float = 0.0,
        longest: float | None = None,
    ) -> ChatReply:
        def attempt(model: str) -> tuple[dict[str, Any], Mapping[str, str]]:
            body: dict[str, Any] = {
                "model": providers.split(model)[1],
                "messages": list(messages),
                "max_completion_tokens": max_tokens,
                "temperature": temperature,
            }
            if tools:
                body["tools"] = list(tools)
                body["tool_choice"] = tool_choice or "auto"
            body.update(model_options(model, bool(tools)))
            body.update(extra or {})
            service = providers.split(model)[0]
            if service == "sky":
                body["max_tokens"] = body.pop("max_completion_tokens")
            elif service != "groq":
                body.pop("reasoning_effort", None)
                # Their thinking counts too, and MiniMax thinks before every answer.
                body["max_tokens"] = body.pop("max_completion_tokens") + (4000 if service == "nvidia" else 1500)
                if service == "zai":
                    body["thinking"] = {"type": "disabled"}
                    if tools:
                        body["tool_choice"] = "auto"  # the only choice it accepts
                if model.startswith(("gemini:", "openrouter:")):
                    body["reasoning_effort"] = "low"
            return self._request(
                "/chat/completions", json.dumps(body).encode(), "application/json", model, quick
            )

        if "sky" in self._others:
            models = [f"sky:{_purpose(messages, extra or {}, quick)}"]
        model, data = self._race(models, attempt, cancelled, hedge) if hedge and models else self._with_fallback(models, attempt, cancelled, quick, longest)
        message = data["choices"][0]["message"]
        return ChatReply(
            model=model,
            content=_THOUGHTS.sub("", message.get("content") or ""),
            tool_calls=message.get("tool_calls") or [],
            raw=message,
            usage=data.get("usage") or {},
        )

    # ------------------------------------------------------------- speech to text

    def _deepgram(self, wav: bytes, language: str | None, vocabulary: str) -> tuple[dict[str, Any], Mapping[str, str]]:
        """The same recording through Deepgram, answered in Whisper's form."""
        words = [w.strip() for w in vocabulary.split(",") if w.strip()][:50]
        query = urllib.parse.urlencode([
            ("model", providers.split(DEEPGRAM)[1]), ("language", language or "multi"), ("smart_format", "true"),
            ("mip_opt_out", "true"),  # do not keep the recording to improve their models
            *(("keyterm", w) for w in words),
        ])  # fmt: skip
        data, headers = self._request(f"/listen?{query}", wav, "audio/wav", DEEPGRAM)
        try:
            text = data["results"]["channels"][0]["alternatives"][0]["transcript"]
        except (KeyError, IndexError, TypeError):
            raise OSError("Deepgram sent an unreadable answer") from None
        return {"text": text}, headers

    def transcribe(
        self,
        wav: bytes,
        model: str = "whisper-large-v3-turbo",
        language: str | None = None,
        vocabulary: str = "",
        patient: bool = True,
    ) -> str:
        """Speech to text. Returns "" for silence, noise and Whisper's made-up phrases."""
        boundary = uuid.uuid4().hex
        fields: list[tuple[str, str]] = [
            ("model", "hear" if "sky" in self._others else model),
            ("response_format", "verbose_json"),
            ("temperature", "0"),
        ]
        if vocabulary.strip():
            fields.append(("prompt", vocabulary.strip()[:450]))  # Whisper reads at most 224 tokens
        if language:
            fields.append(("language", language))
        parts = [
            f'--{boundary}\r\nContent-Disposition: form-data; name="{n}"\r\n\r\n{v}\r\n'.encode()
            for n, v in fields
        ]
        parts.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; '
            f'filename="speech.wav"\r\nContent-Type: audio/wav\r\n\r\n'.encode()
            + wav
            + b"\r\n"
        )
        body = b"".join(parts) + f"--{boundary}--\r\n".encode()
        content_type = f"multipart/form-data; boundary={boundary}"

        def attempt(m: str) -> tuple[dict[str, Any], Mapping[str, str]]:
            if m == DEEPGRAM:
                return self._deepgram(wav, language, vocabulary)
            return self._request("/audio/transcriptions", body, content_type, m)

        fallback = [model] + [m for m in ("whisper-large-v3-turbo", "whisper-large-v3") if m != model]
        if self._others.get("deepgram"):
            fallback.append(DEEPGRAM)
        if "sky" in self._others:
            fallback = ["sky:hear"]
        _, data = self._with_fallback(fallback, attempt, longest=USER_WAITS if patient else 1.0)
        text = str(data.get("text", "")).strip()
        segments = [s for s in data.get("segments") or [] if isinstance(s, dict)]
        if segments and all(float(s.get("no_speech_prob") or 0) > 0.6 for s in segments):
            return ""
        plain = re.sub(r"[^\w ]+", "", text).strip().lower()
        if plain in _NOISE_PHRASES or (vocabulary and plain == re.sub(r"[^\w ]+", "", vocabulary).strip().lower()):
            return ""
        # In noise Whisper may "hear" the list of names it was given.
        if text.count(",") >= 2 and plain in re.sub(r"[^\w ]+", "", vocabulary).strip().lower():
            return ""
        return text


DEEPGRAM = "deepgram:nova-3"


# What Whisper tends to "hear" in background noise.
_NOISE_PHRASES = frozenset(
    {"", "you", "thank you", "thanks", "thank you very much", "thanks for watching", "bye",
     "thank you for watching", "please subscribe", "subscribe", "uh", "um", "hmm", "mm", "so"}
)  # fmt: skip


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect would send the key to another address."""

    def redirect_request(self, *_: Any, **__: Any) -> None:
        return None


_OPENER = wire.Lines(urllib.request.build_opener(_NoRedirect))


def _purpose(messages: Sequence[Mapping[str, Any]], extra: Mapping[str, Any], quick: bool) -> str:
    """What the product's server is asked for; it knows which model is best at it today."""
    if any(t.get("type") == "browser_search" for t in extra.get("tools", ())):
        return "search"
    if any(isinstance(m.get("content"), list) for m in messages):
        return "see"
    return "act" if quick else "think"


def model_options(model: str, with_tools: bool) -> dict[str, Any]:
    """Per-model reasoning settings that keep replies fast and short."""
    if model.startswith("openai/gpt-oss"):
        return {"reasoning_effort": "low", "include_reasoning": False}
    if model.startswith("qwen/"):
        # Qwen rejects the default "raw" reasoning format together with tools.
        return {"reasoning_effort": "none", "reasoning_format": "hidden"} if with_tools else {
            "reasoning_effort": "none"
        }
    return {}


def _sleep(seconds: float, cancelled: Callable[[], bool] | None) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if cancelled and cancelled():
            raise GroqError("Cancelled")
        time.sleep(min(0.1, max(0.0, deadline - time.monotonic())))


def tool_arguments(call: Mapping[str, Any]) -> dict[str, Any]:
    """Parse a tool call's JSON arguments, tolerating an empty string."""
    raw = call.get("function", {}).get("arguments") or "{}"
    try:
        value = json.loads(raw)
    except ValueError as error:
        raise ValueError(f"Bad tool arguments: {raw[:200]}") from error
    if not isinstance(value, dict):
        raise ValueError("Tool arguments must be a JSON object")
    return value


def check_services(settings: Any) -> list[str]:
    """Send one tiny request to every service that is set up; one line about each."""
    if not product.ONLINE_AI:
        from . import brain

        if not brain.installed():
            return [f"✓ The offline AI is downloaded at the first start ({brain.MEGABYTES} MB)"]
        thinker = brain.Brain()
        started = time.monotonic()
        try:
            thinker.chat((), [{"role": "user", "content": "Reply with OK"}], max_tokens=10)
            return [f"✓ Offline AI ({brain.NAME}): works ({time.monotonic() - started:.1f} s)"]
        except GroqError as error:
            return [f"✗ {error}"]
        finally:
            thinker.stop()
    lines = []
    try:
        client = Groq(settings.api_key, others=settings.other_keys(), device=settings.device_id)
        if "sky" in settings.other_keys():
            client.chat([], [{"role": "user", "content": "Reply with OK"}], max_tokens=30)
            return [f"✓ {product.NAME}: works"]
    except AuthError as error:
        return [f"✗ {product.NAME if product.SERVER else 'Groq'}: {error}"]
    except GroqError as error:
        return [f"✗ {product.NAME}: {error}"]
    jobs = {"Groq": ["openai/gpt-oss-20b"]}
    for name in settings.other_keys():
        if name == "deepgram":
            continue
        jobs[providers.PROVIDERS[name].title] = providers.models({name: settings.other_keys()[name]})
    if settings.local_model.strip():
        jobs[providers.PROVIDERS["local"].title] = [f"local:{settings.local_model.strip()}"]
    for title, names in jobs.items():
        try:
            reply = client.chat(names, [{"role": "user", "content": "Reply with OK"}], max_tokens=30)
            lines.append(f"✓ {title}: works ({providers.split(reply.model)[1]})")
        except GroqError as error:
            lines.append(f"✗ {title}: {str(error)[:220]}")
    if "deepgram" in settings.other_keys():
        title = providers.PROVIDERS["deepgram"].title
        try:
            client._with_fallback([DEEPGRAM], lambda _: client._deepgram(_silence(), None, ""))
            lines.append(f"✓ {title}: works")
        except GroqError as error:
            lines.append(f"✗ {title}: {str(error)[:220]}")
    return lines


def _silence() -> bytes:
    """Half a second of nothing, to try a voice service with."""
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(16000)
        out.writeframes(bytes(16000))
    return buffer.getvalue()
