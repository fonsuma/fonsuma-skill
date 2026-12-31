"""From a request to a result, without ever paying twice for it. Shopping plans follow other rules, see plans.py.

    quote ──► approval ──► written down ──► sent once ──► accepted ──► result shown
                                               │
                                    no reply?  └──► ask with the same number
                                                      accepted      follow it, nothing new is bought
                                                      not received  proves nothing yet, it may still arrive
                                                                    close it, and only then start again

Each order number is sent exactly once. Asking, closing and reading are free and can be repeated.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import re
import time
from typing import Any, Callable, Dict, List, Optional

from . import client as wire
from .client import Client, NoReply, NotSent, Refused, Reply, listing
from .inputs import Request
from .journal import Journal, Order, Unusable

# The lookup ran, or was let go, and nothing was charged. Anything else that Fonsuma refuses was never started.
EMPTY = ("not_found", "no_answer", "unreadable", "cancelled")
SAID_NO = (*EMPTY, "temporarily_unavailable", "at_capacity", "free_capacity")      # the only 5xx answers that are a clear no
KEY_TROUBLE = ("bad_key", "key_expired", "account_suspended", "marketplace_not_allowed")
NUMBER = re.compile(r"(lk|bt)_[A-Za-z0-9_-]{1,80}")      # a lookup or a batch. It goes into an address later, so it has to look like one
YOUNG = 60          # seconds during which an order may simply still be on its way
SILENCE = 180       # seconds without any reply after which waiting stops


@dataclass
class Quote:
    credits: int
    usd: float
    number: str
    raw: Dict[str, Any]
    short: str = ""             # the error it would end in right now, such as not_enough_credits
    until: float = 0.0          # only for a plan: when it ends


@dataclass
class Found:
    """What Fonsuma says about an order number: accepted, closed, not_received, or deleted, which is handled earlier and
    then removed at the customer's request. Whether that one was charged is not said."""
    state: str
    remote: str = ""
    credits: Optional[int] = None
    raw: Dict[str, Any] = field(default_factory=dict)


SEEN = {"request_closed": Found("closed", credits=0), "request_deleted": Found("deleted")}


@dataclass
class Result:
    """What there is to show. ``final`` is False while it is still running."""
    remote: str
    final: bool
    data: Dict[str, Any]
    error: Optional[Refused] = None
    credits: Optional[int] = None
    order: Optional[Order] = None
    plan: bool = False          # everything a shopping plan has to show, not only its search


class Stop(Exception):
    """An expected end that is not a result. ``what`` names a message in words.py."""

    def __init__(self, what: str, /, *, order: Optional[Order] = None, error: Optional[Refused] = None, **facts: Any) -> None:
        super().__init__(what)
        self.what, self.order, self.error, self.facts = what, order, error, facts


def is_batch(remote: str) -> bool:
    return remote.startswith("bt_")


def _remote(data: Dict[str, Any]) -> str:
    """The lookup or batch number in a reply."""
    value = data.get("batch_id") or data.get("lookup_id")
    if not isinstance(value, str) or not NUMBER.fullmatch(value):
        raise NoReply("no lookup or batch number")
    return value


def whole_number(value: Any) -> Optional[int]:
    """A whole number, or nothing."""
    return value if type(value) is int and value >= 0 else None


class Orders:
    def __init__(self, client: Client, journal: Journal, tell: Callable[..., None], wait: float) -> None:
        self.client, self.journal, self.tell, self.wait = client, journal, tell, wait
        self.current: Optional[Order] = None      # for the message after Ctrl-C

    def keep(self, write: Callable[..., None], key: str, *values: Any) -> None:
        """Updates the record of an order that Fonsuma already has. If that fails, the customer still gets the result."""
        try:
            write(key, *values)
        except Unusable as error:
            self.tell("record_lost", why=str(error), order=key)

    # ---------- what became of an order ----------
    def _about(self, method: str, key: str, **how: Any) -> Dict[str, Any]:
        try:
            return self.client.ask(method, "/v1/requests", order=key, **how).data
        except Refused as error:
            if error.code in ("not_received", "request_closed", "request_deleted", *KEY_TROUBLE):
                raise
            raise NoReply(error.code) from None      # any other error, such as a plain "not found", does not answer the question

    def ask(self, key: str, **how: Any) -> Found:
        """Free, and safe to repeat."""
        try:
            data = self._about("GET", key, **how)
        except Refused as error:
            if error.code == "not_received":
                return Found("not_received")
            if error.code in SEEN:
                return SEEN[error.code]
            raise
        return Found("accepted", _remote(data), whole_number(data.get("credits_used")), data)

    def close(self, key: str) -> Found:
        """Have Fonsuma refuse this number from now on. Only then is it certain that nothing was, or will be, bought. Ask
        first: a number whose record was deleted is reported as closed here, although it may have been charged."""
        try:
            data = self._about("DELETE", key)
        except Refused as error:
            if error.code in SEEN:
                return SEEN[error.code]
            raise
        if data.get("closed") is True:
            return Found("closed", credits=0)
        if data.get("closed") is False:
            return Found("accepted", _remote(data), whole_number(data.get("credits_used")), data)
        raise NoReply("no answer to the question whether it was closed")

    def settle(self, order: Order, close: bool = False) -> Found:
        """Find out about an open order. With ``close``, one that never arrived is closed, so that it never can."""
        if order.remote:
            return Found("accepted", order.remote)
        try:
            for wait in (0, 1, 2, 4) if time.time() - order.created < YOUNG else (0,):
                if wait:
                    wire.pause(wait)
                found = self.ask(order.key)
                if found.state != "not_received":
                    break
            if found.state == "not_received" and close:
                found = self.close(order.key)
        except (NotSent, NoReply) as error:      # being offline does not answer the question
            raise Stop("unchecked", order=order, why=str(error)) from None
        except Refused as error:
            raise Stop("refused", order=order, error=error) from None
        if found.state == "accepted":
            self.keep(self.journal.accepted, order.key, found.remote)
            order.remote, order.state = found.remote, "accepted"
        elif found.state == "closed":
            self.keep(self.journal.settled, order.key, "closed", 0)
            order.state = "closed"
        elif found.state == "deleted":      # stays open, so that nothing is bought in its place until the customer says so
            raise Stop("deleted", order=order)
        return found

    # ---------- buying ----------
    def quote(self, request: Request) -> Quote:
        """Free. Also Fonsuma's check of every value, so nothing has to be repeated here."""
        data = self.client.ask("POST", "/v1/quote", request.quote, auth="use").data
        credits, usd, lines, number = whole_number(data.get("credits")), data.get("usd"), data.get("lookups"), data.get("quote_id")
        whole = request.kind != "batch" or isinstance(lines, list) and len(lines) == len(request.lookups) and all(isinstance(x, dict) for x in lines) \
            and sum(x.get("credits") or 0 for x in lines) == credits
        if credits is None or not isinstance(usd, (int, float)) or not whole:
            raise NoReply("the quote does not add up")
        return Quote(credits, usd, number if isinstance(number, str) else "", data, str(data.get("reason") or "refused") if data.get("can_run") is False else "")

    def buy(self, request: Request, approve: Callable[[Quote, Optional[Order]], None]) -> Result:
        """``approve`` shows the quote and raises Stop unless the customer agrees to it."""
        begun = time.time()
        self.client.need_key()
        for _ in range(3):
            order = self.journal.opened(request.mark) or self._adopt(request)
            if order:
                self.tell("earlier_order", order=order.key, since=order.created)
                found = self.settle(order, close=True)
                if found.state == "accepted":
                    self.tell("earlier_accepted", remote=found.remote)
                    return self.follow(found.remote, order, bought=True)
                self.tell("earlier_closed")
            quote = self.quote(request)
            approve(quote, self.journal.last(request.mark))
            if not quote.number:
                raise NoReply("the quote has no number")
            order, mine = self.journal.reserve(request.mark, request.kind, request.label, quote.credits, begun)
            if mine:
                return self.send(order, request, quote)
            if order.state == "shown" and order.remote:      # another run of the same command was faster
                self.tell("earlier_accepted", remote=order.remote)
                return self.follow(order.remote, order, bought=True)
        raise Stop("unconfirmed", order=order)

    def _adopt(self, request: Request) -> Optional[Order]:
        """The same request, sent with another key and never confirmed. If that key belonged to this account, it is ours."""
        other = self.journal.under_another_key(request.mark)
        if not other:
            return None
        try:
            state = self.ask(other.key).state
        except (NotSent, NoReply) as error:
            raise Stop("unchecked", order=other, why=str(error)) from None
        if state == "deleted":
            raise Stop("deleted", order=other)
        if state == "accepted":
            return other
        self.tell("other_key", order=other.key)
        return None

    def send(self, order: Order, request: Request, quote: Quote) -> Result:
        body = dict(request.body, quote_id=quote.number, max_credits=quote.credits)
        self.current = order
        try:
            reply = self._post(f"/v1/{request.path}", body, order)
        except NotSent:
            self.journal.unsent(order.key)
            self.current = None
            raise
        except Refused as error:
            if error.status < 500 or error.code in SAID_NO:
                return self._refused(order, error)
            reply = None      # an error on Fonsuma's side does not say whether the order was taken
        except NoReply:
            reply = None
        remote = _remote_or_none(reply) if reply else None
        if remote:
            self.keep(self.journal.accepted, order.key, remote)
            order.remote, order.state = remote, "accepted"
        else:
            remote, reply = self._recover(order).remote, None
        return self.follow(remote, order, reply, bought=True)

    def _post(self, path: str, body: Dict[str, Any], order: Order) -> Reply:
        """Sent once. Only a connection that was never made is tried again, because nothing has left by then.
        A quick lookup answers this request directly. A slower one, and every batch, gives its number first."""
        for wait in (1, 3, None):
            try:
                return self.client.call("POST", path, body, order=order.key, prefer="wait=10")
            except NotSent as error:
                if wait is None or str(error) == "certificate":
                    raise
            wire.pause(wait)
        raise AssertionError("unreachable")

    def _refused(self, order: Order, error: Refused) -> Result:
        """A clear no. Nothing was bought, or the lookup already ran and found nothing."""
        found = None
        if error.code in EMPTY:
            try:
                found = self.ask(order.key, pauses=())
            except (NotSent, NoReply, Refused):
                pass
        if found and found.state == "accepted":
            self.keep(self.journal.accepted, order.key, found.remote)
            order.remote = found.remote
            return Result(found.remote, True, {}, error, found.credits, order)
        if error.code == "request_deleted":
            raise Stop("deleted", order=order)
        self.keep(self.journal.settled, order.key, "closed" if error.code == "request_closed" else "refused", 0)
        order.state = "refused"
        if error.code in EMPTY:
            return Result("", True, {}, error, 0, order)
        raise Stop("refused", order=order, error=error)

    def _recover(self, order: Order) -> Found:
        """The reply was lost. Ask for a while. If there is still no answer, the order stays open and nothing is sent again."""
        self.tell("checking", order=order.key)
        for wait in (0, 1, 2, 4, 8):
            if wait:
                wire.pause(wait)
            try:
                found = self.ask(order.key, pauses=())
            except (NotSent, NoReply, Refused):
                continue
            if found.state == "accepted":
                self.keep(self.journal.accepted, order.key, found.remote)
                order.remote, order.state = found.remote, "accepted"
                return found
            if found.state == "closed":
                self.keep(self.journal.settled, order.key, "closed", 0)
                order.state = "closed"
                raise Stop("closed", order=order)
            if found.state == "deleted":
                raise Stop("deleted", order=order)
        raise Stop("unconfirmed", order=order)

    # ---------- reading ----------
    def follow(self, remote: str, order: Optional[Order] = None, reply: Optional[Reply] = None, wait: Optional[float] = None, bought: bool = False) -> Result:
        """Read until it is finished or the time is up. The work goes on at Fonsuma either way. ``bought`` says that this
        command paid for it, so trouble with the key must not sound as if nothing had been bought."""
        heard = time.monotonic()
        until, step = heard + (self.wait if wait is None else wait), 1.0
        self.current = order or self.current
        path = f"/v1/{'batches' if is_batch(remote) else 'lookups'}/{remote}"
        while True:
            pace = None
            try:
                got = reply or self.client.call("GET", path, timeout=max(10.0, min(self.client.timeout, until - time.monotonic())))
                running = got.data.get("status") == "running" or got.status == 202 and not is_batch(remote)
                if not running:
                    return self._whole(remote, got.data, order)
                pace, last, heard = got.wait, got.data, time.monotonic()
            except (NotSent, NoReply) as error:
                if time.monotonic() >= min(until, heard + SILENCE):
                    raise Stop("lost_contact", order=order, remote=remote, why=str(error)) from None
                last = {}
            except Refused as error:
                if error.code == "too_many_requests" or error.code == "internal_error":
                    pace, last = error.wait, {}
                elif error.code in KEY_TROUBLE:
                    raise Stop("lost_contact" if bought else "refused", order=order, error=error, remote=remote, why=error.message) from None
                else:
                    return Result(remote, True, {}, error, self._cost(order), order)
            reply = None
            self.tell("progress", remote=remote, data=last)
            left = until - time.monotonic()
            if left <= 0:
                return Result(remote, False, last, None, None, order)
            wire.pause(min(max(step, pace or 0), max(left, 0.1)))
            step = min(step * 1.6, 5.0)

    def _cost(self, order: Optional[Order]) -> Optional[int]:
        try:
            return self.ask(order.key, pauses=()).credits if order and order.kind != "plan" else None
        except (NotSent, NoReply, Refused):
            return None

    def _whole(self, remote: str, data: Dict[str, Any], order: Optional[Order]) -> Result:
        """A batch gives its results 25 lines at a time. Half of them is not a result, so a page that fails is an error."""
        if not is_batch(remote):
            return Result(remote, True, data, None, whole_number(data.get("credits_used")), order)
        lines: List[Dict[str, Any]] = []
        page, pages = 1, 1
        while page <= pages:
            try:
                got = self.client.ask("GET", f"/v1/batches/{remote}", query={"results": "true", "page": page}).data
            except (NotSent, NoReply) as error:
                raise Stop("lost_contact", order=order, remote=remote, why=str(error)) from None
            pages = whole_number(got.get("pages")) or 1
            lines += [x for x in listing(got.get("lookups")) if type(x.get("index")) is int]
            page += 1
        whole = {**{k: v for k, v in got.items() if k not in ("page", "pages")}, "lookups": lines}
        if len({x.get("index") for x in lines}) != whole.get("total", len(lines)):
            raise Stop("lost_contact", order=order, remote=remote, why="some lines are missing")
        return Result(remote, True, whole, None, whole_number(whole.get("credits_used")), order)


def _remote_or_none(reply: Reply) -> Optional[str]:
    try:
        return _remote(reply.data)
    except NoReply:
        return None
