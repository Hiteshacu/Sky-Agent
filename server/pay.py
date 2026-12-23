"""Paid subscriptions through Razorpay (cards and UPI Autopay).

The customer pays on Razorpay's own page; this server never sees a card or UPI number. Razorpay then reports
every payment to /v1/razorpay. Such a report may come twice, late or in the wrong order, so each one is only
used if it carries the subscription further than it already is.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import time
from typing import Any

import httpx

from .store import Store

API = "https://api.razorpay.com/v1"
GRACE = 3 * 86400  # Razorpay tries a failed payment again for some days; the customer can go on working meanwhile
MONTHS = 120  # Razorpay wants a number of payments
LINK_LIVES = 2 * 86400
log = logging.getLogger("sky.pay")


class PayError(Exception):
    """Razorpay did not do what was asked."""


class Razorpay:
    def __init__(self, store: Store, plans: dict[str, Any], client: httpx.AsyncClient) -> None:
        self.store, self.plans, self.client = store, plans, client

    @property
    def ready(self) -> bool:
        return bool(all(os.environ.get(k) for k in ("RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET", "RAZORPAY_WEBHOOK_SECRET")) and self.on_sale())

    def on_sale(self) -> list[str]:
        return [name for name, plan in self.plans.items() if plan.get("price_inr") and plan.get("razorpay_plan")]

    async def _post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        login = (os.environ["RAZORPAY_KEY_ID"], os.environ["RAZORPAY_KEY_SECRET"])
        try:
            reply = await self.client.post(f"{API}{path}", json=body, auth=login)
            data = reply.json()
        except (httpx.HTTPError, ValueError) as error:
            raise PayError(type(error).__name__) from None
        if reply.status_code != 200 or not isinstance(data, dict):
            raise PayError(f"HTTP {reply.status_code}: {str((data.get('error') or {}).get('description', ''))[:200] if isinstance(data, dict) else ''}")
        return data

    async def link(self, customer: int, plan: str) -> str:
        """A page where the customer can start paying for this plan."""
        paid_until = self.store.paid_until(customer, plan)  # cancelled, and now wanted again: pay when that time is over
        later = {"start_at": int(paid_until)} if paid_until > time.time() + 3600 else {}
        made = await self._post("/subscriptions", {
            **later,
            "plan_id": self.plans[plan]["razorpay_plan"], "total_count": MONTHS, "customer_notify": True,
            "expire_by": int(time.time()) + LINK_LIVES, "notes": {"customer": str(customer)},
        })  # fmt: skip
        url = str(made.get("short_url", ""))
        if not url.startswith("https://") or not made.get("id"):
            raise PayError("no payment page came back")
        self.store.add_subscription(str(made["id"]), customer, plan)
        return url

    async def cancel(self, customer: int) -> bool:
        """No further payments; what is paid stays usable until its end. False: there was nothing to cancel."""
        live = self.store.subscriptions(customer)
        for id_, _, paid_until in live:
            await self._end(id_, at_cycle_end=paid_until > time.time())
        return bool(live)

    async def _end(self, id_: str, at_cycle_end: bool) -> None:
        try:
            await self._post(f"/subscriptions/{id_}/cancel", {"cancel_at_cycle_end": at_cycle_end})
        except PayError as error:
            if "cancelled status" not in str(error) and "expired status" not in str(error):  # it has ended already
                raise
        self.store.end_subscription(id_)

    @staticmethod
    def genuine(body: bytes, signature: str) -> bool:
        secret = os.environ.get("RAZORPAY_WEBHOOK_SECRET", "")
        wanted = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
        return bool(secret) and hmac.compare_digest(wanted.encode(), signature.encode())

    async def report(self, body: bytes) -> None:
        """Something happened to a subscription. Raises ValueError for an unreadable report, PayError to get it again."""
        try:
            data = json.loads(body)
            event = str(data["event"])
            if not event.startswith("subscription."):
                return
            entity = data["payload"]["subscription"]["entity"]
            id_, end = str(entity["id"]), float(entity.get("current_end") or 0)
        except (KeyError, TypeError, AttributeError) as error:
            raise ValueError("unknown form") from error
        known = self.store.subscription(id_)
        if known is None:
            log.warning("%s for a subscription that was not made here", event)
            return
        customer, plan = known
        if event == "subscription.charged":
            if not self.store.paid(id_, customer, plan, end, GRACE):
                log.warning("a late, repeated or replaced payment for %s: the plan of customer %s stays as it is", id_, customer)
            # After a change of plan the earlier subscription must not be charged any more.
            for old, _, _ in self.store.subscriptions(customer, before=id_):
                await self._end(old, at_cycle_end=False)
        elif event in ("subscription.cancelled", "subscription.completed", "subscription.halted"):
            self.store.end_subscription(id_)
        log.info("%s, customer %s", event, customer)
