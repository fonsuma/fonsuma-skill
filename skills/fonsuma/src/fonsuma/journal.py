"""A small record, on this computer, of orders whose outcome still matters.

An order is written here before it is sent. If the reply is lost, or the program is stopped, the record still has the
number the order was sent under, and Fonsuma can be asked what became of it. One request has at most one open order,
and the database enforces that, so two terminals cannot buy the same thing twice.

What is kept: the order number, a fingerprint of the request, a short description such as "search jd: Tarnfell", the
approved cost, and the lookup or batch number. A shopping plan is continued by repeating its request, so for a plan the
approved request is kept as well. The API key is never written. A shortened hash tells two accounts apart. Orders that
have been dealt with are forgotten after 30 days.

An order goes from ``sent`` (no answer known yet) to ``accepted`` (Fonsuma has it, the result was not shown yet) to one
of ``shown``, ``refused`` and ``closed``. A plan that the customer gave up is ``dropped``.
"""
from __future__ import annotations

from contextlib import closing, contextmanager
from dataclasses import astuple, dataclass
import hashlib
import os
from pathlib import Path
import sqlite3
import sys
import time
from typing import Iterator, List, Mapping, Optional, Tuple
import uuid

KEPT = 30 * 86400
OPEN = ("sent", "accepted")
COLUMNS = "key,account,mark,kind,label,quoted,state,remote,credits,created,updated,body,until,details"


@dataclass
class Order:
    key: str                    # the order number: sent as Idempotency-Key, or given to a plan by Fonsuma (sp_…)
    account: str
    mark: str                   # fingerprint of the request
    kind: str                   # lookup, batch or plan
    label: str
    quoted: int                 # what was approved
    state: str
    remote: Optional[str]       # lk_… or bt_…, for a plan its search
    credits: Optional[int]      # what it cost, once known
    created: float
    updated: float
    body: Optional[str] = None          # these three only for a plan: the approved request, repeated as it is
    until: Optional[float] = None       # after this it cannot be continued
    details: Optional[str] = None       # bt_…, its details and reviews

    @property
    def open(self) -> bool:
        return self.state in OPEN


class Unusable(Exception):
    """The record cannot be read or written. Nothing may be bought without it."""


def folder(env: Mapping[str, str]) -> Path:
    """One place per person, not per directory: the same command must find its order from anywhere."""
    if env.get("FONSUMA_STATE_DIR"):
        return Path(env["FONSUMA_STATE_DIR"]).expanduser().absolute()
    if sys.platform == "win32" and env.get("LOCALAPPDATA"):
        return Path(env["LOCALAPPDATA"]) / "fonsuma"
    home = Path(env["XDG_STATE_HOME"]) if env.get("XDG_STATE_HOME") else Path.home() / ".local" / "state"
    return home / "fonsuma"


def account(key: str, base: str) -> str:
    return hashlib.sha256(f"fonsuma order record\0{base}\0{key}".encode()).hexdigest()[:24] if key else ""


class Journal:
    def __init__(self, where: Path, who: str) -> None:
        self.path, self.who = where / "orders.sqlite3", who

    @contextmanager
    def _open(self) -> Iterator[sqlite3.Connection]:
        """One transaction, on disk when it ends. Never held during a request."""
        try:
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            if not self.path.exists():
                os.close(os.open(self.path, os.O_CREAT | os.O_WRONLY, 0o600))
            with closing(sqlite3.connect(str(self.path), timeout=10, isolation_level=None)) as db:
                db.execute("PRAGMA synchronous=FULL")
                db.execute("PRAGMA fullfsync=ON")
                db.execute("BEGIN IMMEDIATE")
                version = db.execute("PRAGMA user_version").fetchone()[0]
                if version > 1:
                    raise Unusable("newer")
                if not version:
                    db.execute(f"CREATE TABLE orders({COLUMNS.replace('key,', 'key TEXT PRIMARY KEY,')})")
                    db.execute("CREATE UNIQUE INDEX one_open ON orders(account,mark) WHERE state IN ('sent','accepted')")
                    db.execute("PRAGMA user_version=1")
                yield db
                db.execute("COMMIT")      # anything raised above leaves without this, and closing rolls it back
        except (OSError, sqlite3.Error) as error:
            raise Unusable(type(error).__name__) from None

    def _rows(self, where: str, *values: object) -> List[Order]:
        if not self.path.exists():
            return []
        with self._open() as db:
            return [Order(*row) for row in db.execute(f"SELECT {COLUMNS} FROM orders WHERE {where}", values)]

    def opened(self, mark: str) -> Optional[Order]:
        """The open order for this request, if there is one."""
        return next(iter(self._rows("account=? AND mark=? AND state IN ('sent','accepted')", self.who, mark)), None)

    def under_another_key(self, mark: str) -> Optional[Order]:
        """The same request, still open, sent with a different key. It may or may not be the same account."""
        return next(iter(self._rows("account<>? AND mark=? AND state IN ('sent','accepted') ORDER BY created DESC", self.who, mark)), None)

    def last(self, mark: str) -> Optional[Order]:
        """The latest time this request was bought and shown."""
        return next(iter(self._rows("account=? AND mark=? AND state='shown' AND credits>0 ORDER BY updated DESC", self.who, mark)), None)

    def all(self) -> List[Order]:
        return self._rows("1 ORDER BY created DESC")

    def find(self, ref: str) -> List[Order]:
        """By order number, the beginning of one, or the lookup or batch number."""
        exact = self._rows("key=? OR remote=? OR details=? ORDER BY created DESC", ref, ref, ref)
        if exact or len(ref) < 6:
            return exact[:1]
        return self._rows("substr(key,1,?)=? ORDER BY created DESC", len(ref), ref)

    def reserve(self, mark: str, kind: str, label: str, quoted: int, since: float, plan: Optional[Tuple[str, str, float]] = None) -> Tuple[Order, bool]:
        """Write the order down before it is sent. False means that someone else already has it.

        That covers an order still open, and one that another run of the same command finished after this run began:
        both answer this command, so neither is a reason to buy again. ``plan`` is its number, its request and its end.
        """
        now = time.time()
        with self._open() as db:
            db.execute("DELETE FROM orders WHERE state NOT IN ('sent','accepted') AND updated<?", (now - KEPT,))
            old = db.execute(f"SELECT {COLUMNS} FROM orders WHERE account=? AND mark=? AND (state IN ('sent','accepted') "
                             "OR (state='shown' AND updated>=?)) ORDER BY created DESC", (self.who, mark, since)).fetchone()
            if old:
                return Order(*old), False
            number, body, until = plan or ("fz-" + uuid.uuid4().hex, None, None)
            order = Order(number, self.who, mark, kind, label, quoted, "sent", None, None, now, now, body, until)
            row = astuple(order)
            db.execute(f"INSERT INTO orders({COLUMNS}) VALUES({','.join('?' * len(row))})", row)
        return order, True

    def _set(self, change: str, *values: object) -> None:
        with self._open() as db:
            db.execute(f"UPDATE orders SET updated=?,{change}", (time.time(), *values))

    def accepted(self, key: str, remote: str, details: Optional[str] = None) -> None:
        """Also adopts an order that was sent with an earlier key of the same account."""
        self._set("state='accepted',remote=?,details=COALESCE(?,details),account=? WHERE key=? AND state IN ('sent','accepted')", remote, details, self.who, key)

    def settled(self, key: str, state: str, credits: Optional[int]) -> None:
        self._set("state=?,credits=COALESCE(?,credits) WHERE key=? AND state IN ('sent','accepted')", state, credits, key)

    def over(self, key: str) -> None:
        """Fonsuma says that this plan cannot be continued any more."""
        self._set("until=0 WHERE key=?", key)

    def shown(self, remote: str, credits: Optional[int]) -> None:
        """The result has left this program. From now on the same command is a new purchase. Reading only the search of
        a plan does not count, there may be more to come."""
        if self.path.exists():
            self._set("state='shown',credits=COALESCE(?,credits) WHERE remote=? AND state='accepted' AND kind<>'plan'", credits, remote)

    def unsent(self, key: str) -> None:
        """No connection was made, so there is no order to remember."""
        with self._open() as db:
            db.execute("DELETE FROM orders WHERE key=? AND state='sent' AND remote IS NULL", (key,))
