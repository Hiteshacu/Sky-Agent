"""Manage customers:

python -m server.admin new trial "Asha, tester"     make an activation key (shown once)
python -m server.admin list                         customers, their use and what it cost
python -m server.admin renew 3 31                   31 more days for customer 3
python -m server.admin plan 3 pro                   change the plan
python -m server.admin stop 3 | start 3             switch a key off or on
python -m server.admin devices 3                    let customer 3 move to new laptops
python -m server.admin newkey 3                     a new key for a customer who lost it
python -m server.admin payment sub_abc              whose Razorpay subscription is this?
python -m server.admin sell                         make the plans with a price at Razorpay
"""

from __future__ import annotations

import os
import sys
import time
from typing import Any

import httpx

from .app import database, load_config
from .pay import API
from .store import Store


def sell(plans: dict[str, Any]) -> None:
    """Make a monthly plan at Razorpay for each priced plan that has none yet. No money moves."""
    login = (os.environ["RAZORPAY_KEY_ID"], os.environ["RAZORPAY_KEY_SECRET"])
    for name, plan in plans.items():
        if not plan.get("price_inr") or plan.get("razorpay_plan"):
            continue
        item = {"name": plan["title"], "amount": plan["price_inr"] * 100, "currency": "INR", "description": plan["about"]}
        reply = httpx.post(f"{API}/plans", json={"period": "monthly", "interval": 1, "item": item}, auth=login, timeout=30)
        if reply.status_code == 200:
            print(f'{name}: write "razorpay_plan": "{reply.json()["id"]}" into server/services.json')
        else:
            print(f"{name}: Razorpay answered HTTP {reply.status_code}")


def main(args: list[str]) -> int:
    store, plans = Store(database()), load_config()["plans"]
    match args:
        case ["new", plan, *note] if plan in plans:
            print(store.new_key(plan, plans[plan]["days"], " ".join(note)))
            print("Copy it now: it cannot be shown again.")
        case ["list"]:
            for id_, note, plan, until, active, requests, dollars in store.customers():
                state = "off" if not active else "ended" if until < time.time() else f"until {time.strftime('%d %b %Y', time.gmtime(until))}"
                print(f"{id_:>4}  {plan:<6} {state:<18} {requests:>6} requests  ${dollars:.3f}  {note}")
        case ["renew", id_, days]:
            print("done" if store.change(int(id_), days=float(days)) else "no such customer")
        case ["plan", id_, plan] if plan in plans:
            print("done" if store.change(int(id_), plan=plan) else "no such customer")
        case ["stop" | "start" as word, id_]:
            print("done" if store.change(int(id_), active=word == "start") else "no such customer")
        case ["devices", id_]:
            store.forget_devices(int(id_))
            print("done")
        case ["newkey", id_] if store.change(int(id_)):
            print(store.replace_key(int(id_)))
        case ["payment", id_]:
            found = store.subscription(id_)
            print(f"customer {found[0]}, {found[1]}" if found else "not made here")
        case ["sell"]:
            sell(plans)
        case _:
            print(__doc__)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
