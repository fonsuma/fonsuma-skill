"""A shopping request: Fonsuma chooses the marketplaces, quotes a plan and carries it out step by step.

    quote ──► approval ──► written down ──► approved request ──► searching ──► analyzing ──► completed
                                                   ▲                 (analyzing only in deep mode)
                                                   └── repeated until the plan is completed

Fonsuma knows a plan by the number it gave it, charges it once, and takes the next step whenever the approved request is
repeated. So repeating that request is safe. It is also the only way to ask about a plan, and it starts one that had
never arrived, which is what the customer agreed to. What must not happen is a second plan for the same request.

A plan ends half an hour after its quote, or when prices change. After that the same request buys nothing more. It still
returns what the plan has found, or says that the plan never ran and never will. Only when Fonsuma does not know the plan
any more does nobody say whether it ran. The numbers of its parts are written down as soon as they are known, because
with them the results can be read even then.
"""
from __future__ import annotations

from email.utils import parsedate_to_datetime
import json
import re
import time
from typing import Any, Callable, Dict, Optional

from . import client as wire
from .client import NoReply, NotSent, Refused, Reply, mapping
from .inputs import Request
from .journal import Order
from .orders import EMPTY, KEY_TROUBLE, NUMBER, SAID_NO, SILENCE, Orders, Quote, Result, Stop, whole_number
from .show import moment

PER_USD = 1000                  # credits
LIFE = 1800                     # seconds, if a quote does not say how long it lasts
ATTEMPTS = 5                    # without any answer, before a plan counts as unconfirmed
NEVER_RAN = ("plan_expired", "plan_changed")      # said about the approved request: nothing was run or charged, and it never will be


def lasts(quote: Reply) -> float:
    """Seconds until the plan ends, by Fonsuma's own clock at both ends. The clock of this computer may be wrong."""
    try:
        end, now = moment(quote.data.get("expires_at")), parsedate_to_datetime(quote.headers["date"])
        return (end - now).total_seconds() if end else LIFE
    except (KeyError, TypeError, ValueError):
        return LIFE


class Plans:
    def __init__(self, orders: Orders) -> None:
        self.orders, self.client, self.journal, self.tell = orders, orders.client, orders.journal, orders.tell

    def quote(self, request: Request) -> Quote:
        """Free. Fonsuma names the marketplaces and the highest cost."""
        asked, reply = request.body, self.client.ask("POST", "/v1/shopping", request.body)
        data = reply.data
        credits, number, where = whole_number(data.get("credits")), data.get("plan_id"), data.get("marketplaces")
        if data.get("status") != "quoted" or credits is None or not isinstance(number, str) or not re.fullmatch(r"sp_[A-Za-z0-9_-]{1,80}", number):
            raise NoReply("the quote does not add up")
        if data.get("mode") != asked["mode"] or asked.get("intent") not in (None, data.get("intent")) or not isinstance(where, list) or not set(where) <= set(asked.get("marketplaces") or where):
            raise NoReply("the quote is for another request")
        usd, reason = data.get("usd"), data.get("reason")
        short = "" if data.get("enough") is not False else reason if isinstance(reason, str) and reason else self._short_of(credits, data)
        return Quote(credits, usd if isinstance(usd, (int, float)) else credits / PER_USD, number, data, short, time.time() + lasts(reply))

    def _short_of(self, need: int, quote: Dict[str, Any]) -> str:
        """What does not suffice, if the quote only says that something does not."""
        left = whole_number(quote.get("credits_left"))
        if left is not None and left < need:
            return "not_enough_credits"
        daily = whole_number(mapping(self.client.ask("GET", "/v1/credits").data.get("key")).get("daily_left"))
        return "daily_limit" if daily is not None and daily < need else "total_limit"

    def buy(self, request: Request, approve: Callable[[Quote, Optional[Order]], None], limit: Optional[int]) -> Result:
        """``approve`` shows the quote and raises Stop unless the customer agrees to it."""
        begun = time.time()
        self.client.need_key()
        for _ in range(3):
            order = self.journal.opened(request.mark)
            if order:      # agreed to before, so it is continued, but not beyond a lower limit that is given now
                if limit is not None and limit < order.quoted:
                    raise Stop("plan_above_limit", order=order, approved=order.quoted, limit=limit)
                self.tell("earlier_plan" if time.time() < (order.until or 0) else "earlier_plan_over", order=order.key, since=order.created, approved=order.quoted)
                try:
                    return self.go_on(order)
                except Stop as end:
                    if not end.error or end.error.code not in NEVER_RAN:
                        raise
                self.tell("plan_never_ran", order=order.key)      # so this is a new request, with a quote and an approval of its own
                continue
            found = self._of_another_key(request)
            if found:
                return found
            quote = self.quote(request)
            approve(quote, self.journal.last(request.mark))
            body = json.dumps({**request.body, "plan_id": quote.number, "max_credits": quote.credits}, ensure_ascii=False)
            order, mine = self.journal.reserve(request.mark, request.kind, request.label, quote.credits, begun, (quote.number, body, quote.until))
            if mine:
                return self.go_on(order, first=True)
            if order.state == "shown":      # another run of the same command was faster
                self.tell("earlier_accepted")
                return self.go_on(order)
        raise Stop("unconfirmed", order=order)

    def _of_another_key(self, request: Request) -> Optional[Result]:
        """The same request, approved with another key and still open. Only that key can continue the plan, but what its
        search has found can be read with every key of the account."""
        other = self.journal.under_another_key(request.mark)
        if not other:
            return None
        if other.remote:
            found = self.parts(other)
            if not found.error or found.error.code != "not_found":
                self.tell("earlier_accepted")
                return found
            self.orders.current = None
        elif time.time() < (other.until or 0):
            raise Stop("plan_other_key", order=other)
        self.tell("other_key_plan", order=other.key)
        return None

    def go_on(self, order: Order, first: bool = False) -> Result:
        """Repeats the approved request until the plan is completed or the time is up. ``first`` says that it has never
        been sent. Otherwise an earlier one may have arrived, and a refusal does not prove that nothing was bought."""
        body, heard, wait = json.loads(order.body or "{}"), time.monotonic(), self.orders.wait
        until, step, failed, doubt = heard + wait, 1.0, 0, not first
        self.orders.current = order
        while True:
            pace, why, data = None, "", {}      # type: Optional[float], str, Dict[str, Any]
            try:
                got = self.client.call("POST", "/v1/shopping", body)
                pace, data = got.wait, got.data
                if got.status != 202 and data.get("status") != "completed":
                    raise NoReply("unknown state of the plan")
                self._remember(order, data)
                if data.get("status") == "completed":
                    return Result(order.remote or "", True, data, None, whole_number(data.get("credits_used")), order, True)
                failed, heard = 0, time.monotonic()
                self.tell("progress", remote=order.key, data=data)
            except NotSent as error:
                why = str(error)
                if not doubt and (failed == 2 or why == "certificate"):      # nothing has ever left this computer
                    self.journal.unsent(order.key)
                    self.orders.current = None
                    raise
            except NoReply as error:
                why, doubt = str(error), True
            except Refused as error:
                why, pace = error.message, error.wait
                if error.status >= 500 and error.code not in SAID_NO:      # an error on Fonsuma's side does not say how far it came
                    doubt = True
                elif error.code != "too_many_requests" or not doubt:
                    return self._over(order, error, doubt)
            doubt, late = doubt or bool(order.remote), time.monotonic() >= min(until, heard + SILENCE)
            if why:
                failed += 1
                if late if order.remote else failed >= ATTEMPTS:
                    raise Stop("plan_silent" if order.remote else "unconfirmed", order=order, why=why)
            elif late:
                return Result(order.remote or "", False, data, None, None, order, True)
            wire.pause(min(max(step, pace or 0), max(until - time.monotonic(), 0.1) if order.remote else 10))
            step = min(step * 1.6, 5.0)

    def _remember(self, order: Order, data: Dict[str, Any]) -> None:
        search, details = (value if isinstance(value, str) and NUMBER.fullmatch(value) else None for value in (data.get("lookup_id"), data.get("batch_id")))
        details = details or order.details
        if search and (search, details) != (order.remote, order.details):
            self.orders.keep(self.journal.accepted, order.key, search, details)
            order.remote, order.details, order.state = search, details, "accepted"

    def _over(self, order: Order, error: Refused, doubt: bool) -> Result:
        """Fonsuma does not take the plan any further. What that means depends on what is known about it."""
        if error.code in EMPTY and error.code != "not_found":      # it did search, and no marketplace answered. Free, and final
            self.orders.keep(self.journal.settled, order.key, "refused", 0)
            order.state = "refused"
            return Result(order.remote or "", True, {}, error, 0, order, True)
        if order.remote and error.code in KEY_TROUBLE:
            raise Stop("plan_silent" if order.open else "refused", order=order, error=error, why=error.message)
        if order.remote:
            return self.parts(order)
        if doubt and error.code == "not_found":      # the plan is not known any more, which does not say whether it ran
            self.orders.keep(self.journal.over, order.key)
            raise Stop("plan_lost", order=order, error=error)
        if doubt and error.code not in NEVER_RAN:
            raise Stop("refused", order=order, error=error)
        self.orders.keep(self.journal.settled, order.key, "refused", 0)      # never sent, or Fonsuma says that it never ran
        order.state = "refused"
        raise Stop("refused", order=order, error=error)

    def parts(self, order: Order) -> Result:
        """What a plan has found so far, read by the numbers of its parts. For when the plan itself does not answer any more."""
        search = self.orders.follow(order.remote or "", order)
        search.plan = True
        if search.error or not search.final:
            return search
        used, asked = search.credits, json.loads(order.body or "{}")
        if order.details and used is not None:
            try:
                more = whole_number(self.client.ask("GET", f"/v1/batches/{order.details}").data.get("credits_used"))
            except (NotSent, NoReply, Refused):      # the search is there and is shown, only its total is not known
                more = None
            used = None if more is None else used + more
        search.data = {"status": "ended", "mode": asked.get("mode"), "keyword": asked.get("keyword"), "plan_id": order.key, "lookup_id": order.remote,
                       **({"batch_id": order.details} if order.details else {}), "credits_used": used, "search": search.data}
        search.credits = used
        return search
