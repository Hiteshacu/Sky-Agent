"""The product's server: checks the customer, picks an AI, passes the request on, counts the cost.

Run:  uvicorn server.app:app --host 0.0.0.0 --port 8080
It must be reached over https only; hosting companies add that for you.
"""

from __future__ import annotations

import io
import json
import logging
import math
import os
import time
import wave
from collections import defaultdict, deque
from pathlib import Path
from typing import Any

import httpx
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from .pay import PayError, Razorpay
from .store import Customer, Store

HERE = Path(__file__).parent
MAX_CHAT = 6_000_000  # bytes, enough for one screenshot
MAX_SOUND = 3_000_000  # about 90 seconds
MAX_ANSWER = 4000  # tokens
MAX_REPORT = 200_000  # a message from Razorpay
TRIALS_PER_ADDRESS = 3  # a day
AT_ONCE = 4  # requests of one customer at the same time
log = logging.getLogger("sky")


class Refused(Exception):
    """Something the customer may read, so never details of the AI services."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status, self.message = status, message


class Gateway:
    def __init__(self, store: Store, config: dict[str, Any], client: httpx.AsyncClient) -> None:
        self.store, self.config, self.client = store, config, client
        self.pay = Razorpay(store, config["plans"], client)
        self._tries: defaultdict[str, deque[float]] = defaultdict(deque)  # trials and payment pages; only in memory
        self._recent: defaultdict[int, deque[float]] = defaultdict(deque)
        self._open: defaultdict[int, int] = defaultdict(int)
        self._resting: dict[str, float] = {}  # models that are busy or broken, until when

    # ------------------------------------------------------------ who is asking

    def customer(self, request: Request, ended_too: bool = False) -> tuple[Customer, dict[str, Any]]:
        scheme, _, key = request.headers.get("authorization", "").partition(" ")
        customer = self.store.find(key.strip()) if scheme.lower() == "bearer" and key.startswith("sky_") else None
        if customer is None or not customer.active:
            raise Refused(401, "This activation key is not valid. Please check it in Settings.")
        if customer.until < time.time() and not ended_too:
            raise Refused(402, "Your time has ended. Choose a plan under ⋯ → Settings → Account to go on.")
        plan = self.config["plans"].get(customer.plan)
        if plan is None:
            raise Refused(403, "This plan is not offered any more. Please contact support.")
        device = request.headers.get("x-sky-device", "")[:64]
        if len(device) < 16 or not self.store.admit_device(customer.id, device, plan["devices"]):
            raise Refused(403, f"This key is already used on {plan['devices']} device(s), the most for your plan.")
        return customer, plan

    def allow(self, customer: Customer, plan: dict[str, Any]) -> None:
        now, recent = time.monotonic(), self._recent[customer.id]
        while recent and recent[0] < now - 60:
            recent.popleft()
        if len(recent) >= plan["requests_per_minute"] or self._open[customer.id] >= AT_ONCE:
            raise Refused(429, "Too many requests at once. Please try again in 10s.")
        if self.store.spent(customer.id) >= plan["dollars_per_day"]:
            raise Refused(429, "You have used today's AI allowance. Plain commands go on working; the AI is back at midnight UTC.")
        if self.store.spent() >= self.config["all_customers_dollars_per_day"]:
            log.error("The spending limit for all customers is reached")
            raise Refused(503, "The service is very busy today. Please try again later.")
        recent.append(now)

    def _seldom(self, who: str, most: int, seconds: float) -> None:
        now, tries = time.monotonic(), self._tries[who]
        while tries and tries[0] < now - seconds:
            tries.popleft()
        if len(tries) >= most:
            raise Refused(429, "That was asked too often. Please try again later.")
        tries.append(now)

    # --------------------------------------------------------- trial, plans, payment

    async def trial(self, request: Request) -> Response:
        device = request.headers.get("x-sky-device", "")[:64]
        if len(device) < 16:
            raise Refused(400, "The request could not be understood.")
        self._seldom(f"trial {_address(request)}", TRIALS_PER_ADDRESS, 86400)
        plan = self.config["plans"]["trial"]
        try:
            key = self.store.new_trial(device, "trial", plan["days"], self.config["trials_per_day"])
        except ValueError:
            raise Refused(403, "The free trial was already used on this PC. Please choose a plan or enter your activation key.") from None
        if key is None:
            raise Refused(503, "All free trials for today are taken. Please try again tomorrow.")
        return JSONResponse({"key": key, "days": plan["days"]})

    def _offers(self) -> list[dict[str, Any]]:
        if not self.pay.ready:
            return []
        plans = self.config["plans"]
        return [{"plan": n, "title": plans[n]["title"], "price_inr": plans[n]["price_inr"], "about": plans[n]["about"]} for n in self.pay.on_sale()]

    async def subscribe(self, request: Request) -> Response:
        customer, _ = self.customer(request, ended_too=True)
        try:
            plan = json.loads(await _read(request, 1000))["plan"]
        except (ValueError, KeyError, TypeError):
            plan = None
        if not self.pay.ready or plan not in self.pay.on_sale():
            raise Refused(400, "This plan cannot be bought right now.")
        if any(p == plan and until > time.time() for _, p, until in self.store.subscriptions(customer.id)):
            raise Refused(409, "You already have this plan.")
        self._seldom(f"pay {customer.id}", 5, 3600)
        return JSONResponse({"url": await self.pay.link(customer.id, plan)})

    async def cancel(self, request: Request) -> Response:
        customer, _ = self.customer(request, ended_too=True)
        if not await self.pay.cancel(customer.id):
            raise Refused(404, "There is no running subscription.")
        return JSONResponse({"ok": True})

    async def razorpay(self, request: Request) -> Response:
        body = await _read(request, MAX_REPORT)
        if not self.pay.genuine(body, request.headers.get("x-razorpay-signature", "")):
            raise Refused(400, "Wrong signature.")
        try:
            await self.pay.report(body)
        except ValueError:
            raise Refused(400, "The request could not be understood.") from None
        return JSONResponse({"ok": True})

    # --------------------------------------------------------- asking the services

    async def _ask(self, purpose: str, send: Any) -> tuple[dict[str, Any], dict[str, Any]]:
        """Try the services of a route in order; returns the answer and the one that gave it."""
        for choice in self.config["routes"][purpose]:
            service = self.config["services"][choice["service"]]
            key = os.environ.get(service["key"], "").strip()
            name = f"{choice['service']}/{choice['model']}"
            if not key or self._resting.get(name, 0) > time.monotonic():
                continue
            try:
                reply = await send(service["base"], {"Authorization": f"Bearer {key}"}, choice)
                data = reply.json() if reply.status_code == 200 else {}
            except (httpx.HTTPError, ValueError) as error:
                log.warning("%s: %s", name, type(error).__name__)
                self._resting[name] = time.monotonic() + 20
                continue
            if isinstance(data, dict) and (data.get("choices") or "text" in data):
                return data, choice
            log.warning("%s: HTTP %s", name, reply.status_code)
            if reply.status_code != 400:  # 400 is about this one request, not about the service
                self._resting[name] = time.monotonic() + (600 if reply.status_code in (401, 402, 403, 404) else 20)
        raise Refused(503, "The AI is busy right now. Please try again in a moment.")

    async def chat(self, request: Request) -> Response:
        customer, plan = self.customer(request)
        self.allow(customer, plan)
        try:
            body = json.loads(await _read(request, MAX_CHAT))
            purpose, messages = body["model"], body["messages"]
            if purpose not in self.config["routes"] or purpose == "hear" or not isinstance(messages, list) or not messages:
                raise ValueError
            limit = min(max(int(body.get("max_tokens") or 1000), 1), MAX_ANSWER)
        except (ValueError, KeyError, TypeError):
            raise Refused(400, "The request could not be understood.") from None

        async def send(base: str, headers: dict[str, str], choice: dict[str, Any]) -> httpx.Response:
            asked = {k: body[k] for k in ("messages", "tools", "tool_choice", "response_format", "temperature") if k in body}
            asked["model"] = choice["model"]
            asked["max_completion_tokens" if choice["service"] == "groq" else "max_tokens"] = limit + (0 if choice["service"] == "groq" else 1500)
            asked["reasoning_effort"] = choice.get("effort", "low")
            if choice["model"].startswith("openai/") and purpose != "search":
                asked["include_reasoning"] = False
            if choice["model"].startswith("qwen/"):
                asked["reasoning_format"] = "hidden"
            return await self.client.post(f"{base}/chat/completions", json=asked, headers=headers)

        self._open[customer.id] += 1
        try:
            data, choice = await self._ask(purpose, send)
        finally:
            self._open[customer.id] -= 1
        used = data.get("usage") or {}
        self.store.spend(customer.id, (used.get("prompt_tokens", 0) * choice["in"] + used.get("completion_tokens", 0) * choice["out"]) / 1e6)
        return JSONResponse({"choices": data["choices"], "usage": used, "model": purpose})

    async def hear(self, request: Request) -> Response:
        customer, plan = self.customer(request)
        self.allow(customer, plan)
        size = request.headers.get("content-length", "")
        if not size.isdigit():
            raise Refused(411, "The size of the recording is missing.")
        if int(size) > MAX_SOUND + 10_000:
            raise Refused(413, "That recording is too long.")
        async with request.form(max_files=1, max_fields=8) as form:
            upload = form.get("file")
            sound = await upload.read(MAX_SOUND + 1) if upload is not None and not isinstance(upload, str) else b""
            fields = {k: str(form[k])[:600] for k in ("language", "prompt") if form.get(k)}
        try:
            with wave.open(io.BytesIO(sound)) as recording:
                seconds = recording.getnframes() / recording.getframerate()
        except (wave.Error, EOFError, ZeroDivisionError):
            raise Refused(400, "That recording could not be read.") from None
        if len(sound) > MAX_SOUND:
            raise Refused(413, "That recording is too long.")

        async def send(base: str, headers: dict[str, str], choice: dict[str, Any]) -> httpx.Response:
            return await self.client.post(
                f"{base}/audio/transcriptions", headers=headers,
                data={**fields, "model": choice["model"], "response_format": "verbose_json", "temperature": "0"},
                files={"file": ("speech.wav", sound, "audio/wav")},
            )  # fmt: skip

        self._open[customer.id] += 1
        try:
            data, choice = await self._ask("hear", send)
        finally:
            self._open[customer.id] -= 1
        self.store.spend(customer.id, max(seconds, 10) / 3600 * choice["hour"])  # at least 10 seconds are billed
        return JSONResponse({"text": data.get("text", ""), "segments": data.get("segments") or []})

    async def me(self, request: Request) -> Response:
        customer, plan = self.customer(request, ended_too=True)
        paid = self.store.paid_until(customer.id, customer.plan)
        until = paid if paid > time.time() else customer.until  # without the days of grace
        left = max(0.0, 1 - self.store.spent(customer.id) / plan["dollars_per_day"])
        return JSONResponse({
            "plan": plan.get("title", customer.plan), "left_today": round(left, 3), "days_left": max(0, math.ceil((until - time.time()) / 86400)),
            "renews": any(until for _, _, until in self.store.subscriptions(customer.id)), "offers": self._offers(),
        })  # fmt: skip


def _address(request: Request) -> str:
    """Where the request comes from. The hosting company's own proxy adds the last entry, so nobody can make it up."""
    passed_on = request.headers.get("x-forwarded-for", "").rsplit(",", 1)[-1].strip()
    return passed_on or (request.client.host if request.client else "")


async def _read(request: Request, most: int) -> bytes:
    data = bytearray()
    async for part in request.stream():
        data += part
        if len(data) > most:
            raise Refused(413, "The request is too large.")
    return bytes(data)


async def _refused(_: Request, error: Exception) -> Response:
    assert isinstance(error, Refused)
    return JSONResponse({"error": {"message": error.message}}, status_code=error.status)


async def _unpaid(_: Request, error: Exception) -> Response:
    log.error("Razorpay: %s", error)  # an answer other than 200 also makes Razorpay send its report again
    return JSONResponse({"error": {"message": "The payment service does not answer. Please try again in a few minutes."}}, status_code=502)


def build(store: Store, config: dict[str, Any], client: httpx.AsyncClient | None = None) -> Starlette:
    gateway = Gateway(store, config, client or httpx.AsyncClient(timeout=httpx.Timeout(50, connect=8), follow_redirects=False))

    async def alive(_: Request) -> Response:
        return JSONResponse({"ok": True})

    return Starlette(
        routes=[
            Route("/healthz", alive),
            Route("/v1/me", gateway.me),
            Route("/v1/trial", gateway.trial, methods=["POST"]),
            Route("/v1/subscribe", gateway.subscribe, methods=["POST"]),
            Route("/v1/cancel", gateway.cancel, methods=["POST"]),
            Route("/v1/razorpay", gateway.razorpay, methods=["POST"]),
            Route("/v1/chat/completions", gateway.chat, methods=["POST"]),
            Route("/v1/audio/transcriptions", gateway.hear, methods=["POST"]),
        ],
        exception_handlers={Refused: _refused, PayError: _unpaid},
    )


def load_config() -> dict[str, Any]:
    return json.loads((HERE / "services.json").read_text(encoding="utf-8"))  # type: ignore[no-any-return]


def database() -> Path:
    path = Path(os.environ.get("SKY_DB", HERE / "data" / "sky.db"))
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def __getattr__(name: str) -> Any:
    """`app` is made when uvicorn asks for it, so that tests can import this file freely."""
    if name == "app":
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
        logging.getLogger("httpx").setLevel(logging.WARNING)
        return build(Store(database()), load_config())
    raise AttributeError(name)
