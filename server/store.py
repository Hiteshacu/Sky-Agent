"""Customers' activation keys and what they used. No messages, sound or screens are ever stored."""

from __future__ import annotations

import hashlib
import secrets
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path


def today(now: float | None = None) -> str:
    return time.strftime("%Y-%m-%d", time.gmtime(time.time() if now is None else now))


def _hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


@dataclass(frozen=True, slots=True)
class Customer:
    id: int
    plan: str
    until: float
    active: bool


class Store:
    def __init__(self, path: Path | str) -> None:
        self._db = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self._lock = threading.Lock()
        self._db.executescript(
            """
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS customers(id INTEGER PRIMARY KEY, key_hash TEXT UNIQUE NOT NULL,
                note TEXT NOT NULL, plan TEXT NOT NULL, until REAL NOT NULL, active INTEGER NOT NULL DEFAULT 1);
            CREATE TABLE IF NOT EXISTS devices(customer INTEGER NOT NULL, device TEXT NOT NULL, seen REAL NOT NULL,
                PRIMARY KEY(customer, device));
            CREATE TABLE IF NOT EXISTS usage(day TEXT NOT NULL, customer INTEGER NOT NULL, requests INTEGER NOT NULL,
                dollars REAL NOT NULL, PRIMARY KEY(day, customer));
            CREATE TABLE IF NOT EXISTS trials(device TEXT PRIMARY KEY, day TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS subscriptions(number INTEGER PRIMARY KEY, id TEXT UNIQUE NOT NULL,
                customer INTEGER NOT NULL, plan TEXT NOT NULL, paid_until REAL NOT NULL DEFAULT 0, live INTEGER NOT NULL DEFAULT 1);
            """
        )

    def _all(self, sql: str, *values: object) -> list[tuple]:  # type: ignore[type-arg]
        with self._lock:
            return self._db.execute(sql, values).fetchall()

    def new_key(self, plan: str, days: float, note: str = "") -> str:
        """The key is shown once; only its fingerprint is kept, so a stolen database holds no keys."""
        key = "sky_" + secrets.token_urlsafe(24)
        self._all("INSERT INTO customers(key_hash, note, plan, until) VALUES(?,?,?,?)", _hash(key), note, plan, time.time() + days * 86400)
        return key

    def new_trial(self, device: str, plan: str, days: float, most_per_day: int) -> str | None:
        """One trial for each PC, and only so many a day for everybody together. None: too many today."""
        with self._lock:
            if self._db.execute("SELECT 1 FROM trials WHERE device=?", (device,)).fetchone():
                raise ValueError("used")
            if self._db.execute("SELECT COUNT(*) FROM trials WHERE day=?", (today(),)).fetchone()[0] >= most_per_day:
                return None
            self._db.execute("INSERT INTO trials VALUES(?,?)", (device, today()))
        return self.new_key(plan, days, "trial from the app")

    def replace_key(self, customer: int) -> str:
        """A new key for a customer who lost theirs; the old one stops working."""
        key = "sky_" + secrets.token_urlsafe(24)
        self._all("UPDATE customers SET key_hash=? WHERE id=?", _hash(key), customer)
        return key

    def find(self, key: str) -> Customer | None:
        rows = self._all("SELECT id, plan, until, active FROM customers WHERE key_hash=?", _hash(key))
        return Customer(rows[0][0], rows[0][1], rows[0][2], bool(rows[0][3])) if rows else None

    def change(self, customer: int, *, active: bool | None = None, plan: str | None = None, days: float | None = None) -> bool:
        if active is not None:
            self._all("UPDATE customers SET active=? WHERE id=?", int(active), customer)
        if plan:
            self._all("UPDATE customers SET plan=? WHERE id=?", plan, customer)
        if days is not None:  # added to the time that is left
            self._all("UPDATE customers SET until=MAX(until, ?) + ? WHERE id=?", time.time(), days * 86400, customer)
        return bool(self._all("SELECT 1 FROM customers WHERE id=?", customer))

    # ------------------------------------------------------------- subscriptions

    def add_subscription(self, id_: str, customer: int, plan: str) -> None:
        self._all("INSERT INTO subscriptions(id, customer, plan) VALUES(?,?,?)", id_, customer, plan)

    def subscription(self, id_: str) -> tuple[int, str] | None:
        """Whose it is, and for which plan."""
        rows = self._all("SELECT customer, plan FROM subscriptions WHERE id=?", id_)
        return rows[0] if rows else None

    def subscriptions(self, customer: int, before: str = "") -> list[tuple[str, str, float]]:
        """Those that still bring payments: id, plan, paid until. ``before``: only the ones made earlier than that one."""
        rows = self._all("SELECT id, plan, paid_until, number FROM subscriptions WHERE customer=? AND live=1 ORDER BY number", customer)
        newest = next((r[3] for r in rows if r[0] == before), 0) if before else float("inf")
        return [r[:3] for r in rows if r[3] < newest]

    def paid_until(self, customer: int, plan: str) -> float:
        return float(self._all("SELECT COALESCE(MAX(paid_until),0) FROM subscriptions WHERE customer=? AND plan=?", customer, plan)[0][0])

    def end_subscription(self, id_: str) -> None:
        self._all("UPDATE subscriptions SET live=0 WHERE id=?", id_)

    def paid(self, id_: str, customer: int, plan: str, end: float, grace: float) -> bool:
        """A payment came in. False if it is an old report that changes nothing. Reports may come late, twice or in
        another order: only the newest subscription that was ever paid decides about the plan."""
        with self._lock:
            changed = self._db.execute("UPDATE subscriptions SET paid_until=? WHERE id=? AND paid_until<?", (end, id_, end)).rowcount
            newer = self._db.execute(
                "SELECT 1 FROM subscriptions WHERE customer=? AND paid_until>0 AND number>(SELECT number FROM subscriptions WHERE id=?)", (customer, id_)
            ).fetchone()
            if newer:
                return False
            if changed:
                self._db.execute("UPDATE customers SET plan=?, until=MAX(until, ?) WHERE id=?", (plan, end + grace, customer))
        return bool(changed)

    def forget_devices(self, customer: int) -> None:
        self._all("DELETE FROM devices WHERE customer=?", customer)

    def admit_device(self, customer: int, device: str, limit: int) -> bool:
        """Remember this device; False when the customer already uses as many as the plan allows."""
        with self._lock:
            known = {d for (d,) in self._db.execute("SELECT device FROM devices WHERE customer=?", (customer,))}
            if device not in known and len(known) >= limit:
                return False
            self._db.execute("INSERT INTO devices VALUES(?,?,?) ON CONFLICT DO UPDATE SET seen=excluded.seen", (customer, device, time.time()))
            return True

    def spend(self, customer: int, dollars: float) -> None:
        self._all(
            "INSERT INTO usage VALUES(?,?,1,?) ON CONFLICT DO UPDATE SET requests=requests+1, dollars=dollars+excluded.dollars",
            today(), customer, dollars,
        )  # fmt: skip

    def spent(self, customer: int | None = None) -> float:
        """Dollars used today, by one customer or by all."""
        if customer is None:
            return float(self._all("SELECT COALESCE(SUM(dollars),0) FROM usage WHERE day=?", today())[0][0])
        return float(self._all("SELECT COALESCE(SUM(dollars),0) FROM usage WHERE day=? AND customer=?", today(), customer)[0][0])

    def customers(self) -> list[tuple]:  # type: ignore[type-arg]
        return self._all(
            "SELECT c.id, c.note, c.plan, c.until, c.active, COALESCE(SUM(u.requests),0), COALESCE(SUM(u.dollars),0) "
            "FROM customers c LEFT JOIN usage u ON u.customer=c.id GROUP BY c.id ORDER BY c.id"
        )
