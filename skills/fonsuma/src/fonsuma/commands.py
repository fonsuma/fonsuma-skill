"""What each command does, and what it says at the end.

Every command returns an Out: a state that decides the exit code, text for people and the API's own answer for programs.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
import shlex
import sys
import time
import traceback
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import inputs, journal, sheet, show
from .client import KEY_LIKE, SITE, Client, NoReply, NotSent, Refused, api_key, base_url, listing, mapping
from .inputs import ACTIONS, BadInput, Request
from .orders import EMPTY, NUMBER, Found, Orders, Quote, Result, Stop, is_batch, whole_number
from .plans import NEVER_RAN, Plans
from .show import clean, markets, number, usd
from .words import ERRORS, REASONS, STATES, TEXT, Words

EXIT = {
    "finished": 0, "quoted": 0, "accepted": 0,
    "unexpected": 1,
    "not_understood": 2,
    "approval_needed": 3, "declined": 3, "over_limit": 3, "closed": 3,
    "refused": 4,
    "nothing_found": 5,
    "incomplete": 6,
    "running": 7,
    "unconfirmed": 8, "deleted": 8,
    "offline": 9,
    "interrupted": 130,
}
NOT_UNDERSTOOD = ("bad_field", "missing_field", "bad_request", "wrong_link", "not_available", "too_many_lookups", "too_large", "no_such_request")
CHANGED = ("budget_too_low", "quote_expired", "quote_mismatch", "quote_changed", "plan_expired", "plan_changed")
ODD = (TypeError, AttributeError, KeyError, ValueError, IndexError, OverflowError)      # what a reply of an unknown form leads to
UNSAFE_IN_JSON = re.compile("[\x7f-\x9f\u200b-\u200f\u2028-\u202e\u2060-\u2069\ufeff\ud800-\udfff]")


@dataclass
class Out:
    state: str
    message: str = ""
    lines: List[str] = field(default_factory=list)              # for people
    result: Any = None                                          # for programs, as the API returned it
    notes: List[Dict[str, Any]] = field(default_factory=list)
    next: List[str] = field(default_factory=list)               # commands that make sense now
    credits: Dict[str, Any] = field(default_factory=dict)
    error: Optional[Dict[str, Any]] = None
    order: str = ""
    remote: str = ""
    details: str = ""                                           # the second part of a shopping plan
    plan: bool = False                                          # everything of a plan, so showing it settles the plan
    foreign: bool = False                                       # contains text written by sellers and buyers
    shown: bool = False                                         # once printed, the order has been delivered
    say_next: bool = False                                      # print the commands below the message, one per line
    raw: Optional[bytes] = None


# ---------- output ----------
def hide(text: str) -> str:
    """The last line of defense. The key has no reason to be in any text, but nothing may print it if it ever is."""
    held = os.environ.get("FONSUMA_API_KEY")
    if held and len(held.strip()) >= 8:
        text = text.replace(held.strip(), "fsk_…")
    return KEY_LIKE.sub("fsk_…", text)


def as_json(value: Any) -> str:
    """Readable, and safe to print: characters that could steer a terminal are written as escapes."""
    return UNSAFE_IN_JSON.sub(lambda m: f"\\u{ord(m[0]):04x}", hide(json.dumps(value, ensure_ascii=False, indent=2)))


def put_json(body: Dict[str, Any]) -> None:
    text = as_json(body) + "\n"
    try:
        text.encode(getattr(sys.stdout, "encoding", None) or "utf-8")
    except (UnicodeError, LookupError):      # a stream that cannot show the text still gets the same object
        text = hide(json.dumps(body, ensure_ascii=True, indent=2)) + "\n"
    sys.stdout.write(text)


# ---------- one run of the command ----------
class Run:
    def __init__(self, args: argparse.Namespace, say: Words, argv: List[str]) -> None:
        self.args, self.say, self.argv = args, say, argv
        self.json, self.told = args.json, []      # type: Tuple[bool, List[str]]
        self.live = sys.stderr.isatty() and not self.json      # a line that is rewritten in place
        self.line = 0
        key, base = api_key(os.environ.get("FONSUMA_API_KEY")), base_url(os.environ.get("FONSUMA_BASE_URL"))
        if args.timeout is not None and not 0 < args.timeout <= 600:
            raise BadInput("bad_value", name="--timeout", value=args.timeout)
        wait = getattr(args, "wait", None)
        if wait is not None and not 0 <= wait <= 7200:
            raise BadInput("bad_wait")
        if getattr(args, "max_credits", None) is not None and args.max_credits < 0:
            raise BadInput("limit_range")
        if getattr(args, "yes", False) and args.max_credits is None:
            raise BadInput("yes_needs_limit")
        self.client = Client(key, base, args.timeout or 60.0)
        self.record = journal.Journal(journal.folder(os.environ), journal.account(key, base))
        patient = sys.stdout.isatty() and sys.stderr.isatty()
        self.orders = Orders(self.client, self.record, self.tell, wait if wait is not None else 1800.0 if patient else 90.0)
        self.plans = Plans(self.orders)
        if base != SITE:
            self.tell("other_site", url=base)

    # ---------- talking ----------
    def tell(self, name: str, **facts: Any) -> None:
        if name == "progress":
            return self.progress(**facts)
        if "since" in facts:
            facts["ago"] = show.ago(self.say, facts.pop("since"))
        self.write_error(self.say(name, **facts), name)

    def write_error(self, text: str, name: str = "") -> None:
        """Something to know along the way. With --json it is kept for the object."""
        self.wipe()
        if self.json:
            self.told.append({"code": name, "text": hide(text)})      # type: ignore[arg-type]
        else:
            print(hide(text), file=sys.stderr, flush=True)

    def progress(self, remote: str, data: Dict[str, Any]) -> None:
        if not self.line:
            self.line = 1
            self.write_error(self.say("accepted_wait", remote=remote), "accepted_wait")
        if not self.live:
            return
        parts = listing(data.get("marketplaces"))
        done, total = (data.get("done"), data.get("total")) if is_batch(remote) else (sum(p.get("status") != "running" for p in parts), len(parts))
        step = data.get("status") if data.get("status") in ("searching", "analyzing") else ""      # of a shopping plan
        if total or step:
            text = self.say(f"plan_{step}", order=remote) if step else self.say("working", remote=remote, done=done, total=total)
            self.wipe()
            sys.stderr.write(text)
            sys.stderr.flush()
            self.line = 1 + show.width(text)

    def wipe(self) -> None:
        if self.live and self.line > 1:
            sys.stderr.write("\r" + " " * (self.line - 1) + "\r")
            self.line = 1

    # ---------- approval ----------
    def approve(self, request: Request, quote: Quote, last: Optional[journal.Order]) -> None:
        """Shows the cost. Returns only after a yes that covers it."""
        args, say = self.args, self.say
        self.request, self.quoted = request, quote
        asking = not args.yes and sys.stdin.isatty() and sys.stderr.isatty()
        if asking or not self.json:
            print("\n".join(hide(x) for x in self.quote_lines(request, quote)), file=sys.stderr, flush=True)
        for line, value in request.doubts:
            self.tell("rounded_id", line=line, value=value)
        if last and last.remote:
            self.tell("bought_before", since=last.updated, credits=number(last.credits), remote=last.remote)
        others = [f"{o.key} ({clean(o.label)})" for o in self.record.all() if o.open and o.account == self.record.who and o.mark != request.mark]
        if others:
            self.tell("others_open", orders=say.join(others[:3]) + (" …" if len(others) > 3 else ""))
        lines = quote.raw.get("lookups") or []
        invalid = sum(1 for x in lines if x.get("error"))
        if lines and invalid == len(lines):
            raise Stop("none_can_run")
        if quote.short:
            raise Stop("cannot_run", error=Refused(402, quote.short, ""))
        if args.max_credits is not None and quote.credits > args.max_credits:
            raise Stop("over_limit", need=number(quote.credits), limit=number(args.max_credits))
        skip = getattr(args, "skip_invalid", False)
        if args.yes:
            if invalid and not skip:
                raise Stop("some_cannot_run")
            return
        if not asking:
            raise Stop("approval_needed", add=["--skip-invalid"] if invalid and not skip else [])
        sys.stderr.write(say("ask_rest", count=len(lines) - invalid, credits=number(quote.credits)) if invalid else say("ask", credits=number(quote.credits)))
        sys.stderr.flush()
        if sys.stdin.readline().strip().lower() not in ("y", "yes", "是"):
            raise Stop("declined")

    def quote_lines(self, request: Request, quote: Quote) -> List[str]:
        say, raw = self.say, quote.raw
        rows: List[Tuple[str, str]] = []
        lines, cost = [x for x in raw.get("lookups") or [] if isinstance(x, dict)], "cost_value"
        if request.kind == "plan":
            rows += [(say("to_do"), clean(request.body["keyword"])), (say("mode"), show.way(say, "modes", raw.get("mode"))), (say("wanted"), show.way(say, "intents", raw.get("intent"))), (say("where"), markets(say, raw["marketplaces"]))]
            if raw.get("candidate_limit"):
                rows.append((say("compared"), say("compared_value", count=raw["candidate_limit"], names=markets(say, raw.get("candidate_marketplaces") or []))))
                cost = "cost_deep"
            elif raw.get("mode") == "deep":
                rows.append((say("compared"), say("compared_none")))
        elif request.kind == "batch":
            kinds: Dict[str, int] = {}
            for one in request.lookups:
                kinds[one["action"]] = kinds.get(one["action"], 0) + 1
            rows.append((say("to_do_many"), say("lines_value", count=len(lines), kinds=say.join(f"{k} {n}" for k, n in kinds.items()))))
        else:
            rows.append((say("to_do"), clean(inputs.describe(request.lookups[0], 400))))
        rows.append((say("cost"), say(cost, credits=number(quote.credits), usd=usd(quote.usd), extra=number(raw.get("extra_credits", "")))))
        if type(raw.get("credits_left")) is int:
            rows.append((say("balance"), say("balance_value", credits=number(raw["credits_left"]))))
        key = mapping(raw.get("key"))
        for name in ("daily_left", "total_left"):
            if type(key.get(name)) is int:
                rows.append((say(name), say("balance_value", credits=number(key[name]))))
        paused = list(dict.fromkeys([*(raw.get("unavailable") or []), *(m for x in lines for m in x.get("unavailable") or [])]))
        if paused:
            rows.append((say("paused"), say("paused_value", names=markets(say, paused))))
        again, wrong = sum(1 for x in lines if x.get("duplicate")), [(i, x) for i, x in enumerate(lines) if x.get("error")]
        if again:
            rows.append((say("duplicates"), say("duplicates_value", count=again)))
        if wrong:
            rows.append((say("bad_lines"), say("bad_lines_value", count=len(wrong))))
        if raw.get("expires_at"):
            rows.append((say("held_until"), show.local(raw["expires_at"], short=True)))
        out = show.pairs(rows)
        for i, x in wrong[:20]:
            out.append("  " + say("line_problem", line=i + 1, what=clean(inputs.describe(request.lookups[i], 60)), why=show.explain(self.say, x["error"].get("code"), x["error"].get("message"))))
        return out + ([f"  … +{len(wrong) - 20}"] if len(wrong) > 20 else [])

    # ---------- results ----------
    def present(self, r: Result, fresh: bool = False, lookups: Optional[List[Dict[str, Any]]] = None) -> Out:
        say, order = self.say, r.order
        out = Out("finished", remote=r.remote, order=order.key if order else "", details=(order.details or "") if order and r.remote == order.remote else "", result=r.data or None, foreign=True, shown=r.final and bool(r.remote or r.plan), plan=r.plan)
        if order:
            out.credits["approved"] = order.quoted
        if not r.final:
            out.state, out.shown = "running", False
            if order and r.plan:      # a program needs the time as well, because after it nothing more is looked up
                out.message, out.next = say.sentences(say("plan_running", order=order.key), self.plan_hint(order)), [f"fonsuma resume {order.key}"]
            else:
                out.lines, out.next = [say.sentences(say("still_running", remote=r.remote), say("running_next", remote=r.remote))], [f"fonsuma resume {r.remote}"]
            return out
        if r.credits is not None:
            out.credits["used"] = r.credits
        if r.error:
            out.state, out.error, out.result = "nothing_found", r.error.facts, None
            if not order and r.error.code == "not_found":
                out.message = say("not_found_here", remote=r.remote)
            else:
                out.message = show.explain(self.say, r.error.code, r.error.message)
            return out
        if show.gone(mapping(r.data.get("search")) if r.plan else r.data):
            out.state, out.shown, out.message = "deleted", False, say("not_kept", remote=r.remote, billing=self.console("credits"))
            if order and order.open:
                out.message, out.next = say.sentences(out.message, say("deleted_next", order=order.key)), [f"fonsuma cancel {order.key}"]
            return out
        try:
            self.lay_out(out, r, fresh, lookups)
        except ODD:      # it was paid for, so it is delivered, whatever it looks like
            out.state, out.notes = "incomplete", [{"code": "not_checked", "text": say("n_not_checked")}]
            out.lines = [r.remote, say("n_not_checked"), say("written_by"), "", as_json(r.data)]
        return out

    def lay_out(self, out: Out, r: Result, fresh: bool, lookups: Optional[List[Dict[str, Any]]]) -> None:
        """Decides how complete a result is, and writes the text and the notes."""
        say, order, data = self.say, r.order, r.data
        details, picks = order.details if order and r.plan else None, []      # type: Optional[str], List[Dict[str, Any]]
        if r.plan:
            data, picks = r.data["search"], listing(r.data.get("recommendations"))
            count, further = show.results(data), show.further(data)
            out.notes = show.plan_notes(say, r.data, r.remote, details)
            gaps = r.data.get("incomplete") or any(n["code"] == "plan_ended" for n in out.notes)
            out.state = "nothing_found" if not count and not further else "incomplete" if not count or gaps or show.incomplete(data) else "finished"
            head = say("nothing_yet" if further else "nothing_found") if not count else say("found_picks", count=len(picks), total=number(count)) if picks else say("found_rows", count=number(count))
            body = show.picks(say, picks) if picks else show.lookup_text(say, data) if count else []
        elif is_batch(r.remote):
            lines = r.data["lookups"]
            good = [x for x in lines if x.get("status") == "ok"]
            broken = [x for x in lines if x.get("status") == "failed"]
            short = [x for x in lines if show.nothing_yet(x) or isinstance(x.get("result"), dict) and show.incomplete(x["result"])]
            out.state = "nothing_found" if not good and not short else "incomplete" if broken or short else "finished"
            out.notes = show.batch_notes(say, r.data, r.remote)
            head = say("batch_done", good=len(good), total=len(lines))
            body = show.batch_text(say, lines, lookups)
        else:
            count, further = show.results(r.data), show.further(r.data)
            out.state = "nothing_found" if not count and not further else "incomplete" if not count or show.incomplete(r.data) else "finished"
            out.notes = show.notes(say, r.data, r.remote)
            head = say("nothing_yet" if further else "nothing_found") if not count else say("found_one") if show.rows_of(r.data)[0] is None else say("found_rows", count=number(count))
            body = show.lookup_text(say, r.data) if count else []
        if out.state == "nothing_found" and r.credits:      # nothing found is never charged, so this has a form that is not understood here
            raise ValueError("charged, although nothing is there")
        if order and r.credits is not None and r.credits > order.quoted:
            out.notes.insert(0, {"code": "over_approval", "used": r.credits, "approved": order.quoted, "text": say("n_over", used=number(r.credits), approved=number(order.quoted), remote=r.remote)})
        own = r.data.get("status") != "ended" if r.plan else fresh and not is_batch(r.remote)      # the reply says it itself
        left = r.data.get("credits_left") if own else self.balance() if fresh or order else None
        if type(left) is int:
            out.credits["left"] = left
        numbers = [say("used", used=number(r.credits))] if r.credits is not None else []
        numbers += [say("left", left=number(left))] if type(left) is int else []
        at = None if is_batch(r.remote) else show.checked(data)
        out.lines = [f"{say.sentences(head, *numbers)} {r.remote}", *([say("checked_at", when=show.local(at))] if at else [])]
        if body:
            out.lines += [say("written_by"), "", *body]
        if out.notes:
            out.lines += ["", say("notes") + ("：" if say.lang == "zh" else ":"), *("- " + n["text"] for n in out.notes)]
        short = [r.remote] if any(n["code"] in ("incomplete", "no_answer", "unavailable") or n.get("reason") in ("no_answer", "unreadable", "temporarily_unavailable", "cancelled") for n in out.notes) else []
        if details and any(n["code"] == "no_details" for n in out.notes):
            short.append(details)
        out.next = [f"fonsuma missing {x}" for x in short]
        if body:
            free = [say("plan_again", order=order.key), say("all_results", remote=r.remote)] if picks and order else [say("read_free", remote=r.remote)]
            out.lines += ["", say("more_in_json"), *free, *([say("all_details", remote=details)] if details else []), say("export_hint", remote=r.remote)]
        out.lines += [say("missing_hint", remote=x) for x in short]

    def balance(self) -> Optional[int]:
        """Only a courtesy at the end. It must not turn a delivered result into an error."""
        try:
            left = self.client.call("GET", "/v1/credits", timeout=10).data.get("credits")
            return left if type(left) is int else None
        except (NotSent, NoReply, Refused):
            return None

    # ---------- numbers ----------
    def known(self, ref: str) -> Optional[journal.Order]:
        found = self.record.find(ref)
        if len(found) > 1:
            raise BadInput("many_refs", ref=ref)
        return found[0] if found else None

    def key_of(self, ref: str) -> Tuple[str, Optional[journal.Order]]:
        """The number an order was sent under. One that is not on record may come from another program. But a mistyped
        number must not look like an answer: asked to close it, Fonsuma would, and the real order would stay open."""
        order = self.known(ref)
        if not order:
            if re.match(r"(lk|bt|sp)_", ref) or ref.startswith("fz-") and not re.fullmatch(r"fz-[0-9a-f]{32}", ref):
                raise BadInput("no_such_order", ref=clean(ref)[:60])
            self.tell("from_elsewhere", order=clean(ref)[:200])
        return (order.key if order else ref), order

    def remote(self, ref: str) -> Tuple[str, Optional[journal.Order]]:
        """The lookup or batch number behind what was typed. An order that was never confirmed is looked up first. The
        number of a plan stands for its search, and asking about the plan itself could start it, so that is not done here."""
        order = self.known(ref)
        if order and not order.remote:
            if order.state in ("refused", "closed", "dropped", "deleted"):
                raise Stop({"refused": "was_refused", "dropped": "plan_dropped"}.get(order.state, order.state), order=order)
            if order.kind == "plan" or self.orders.settle(order).state != "accepted":
                raise Stop("closed" if order.state == "closed" else "unconfirmed", order=order)
        if not order and ref.startswith("sp_"):
            raise BadInput("no_such_order", ref=clean(ref)[:60])
        remote = ref if NUMBER.fullmatch(ref) else order.remote if order else None
        if not remote or not NUMBER.fullmatch(remote):
            raise BadInput("bad_ref", ref=clean(ref)[:60])
        return remote, order

    def sure(self, key: str, question: Callable[[], Found]) -> Found:
        """What became of an order. Without a connection it stays unknown, which is not the same as nothing."""
        try:
            return question()
        except (NotSent, NoReply) as error:
            raise Stop("unchecked", why=str(error), key=key) from None

    # ---------- commands ----------
    def go(self) -> Out:
        return getattr(self, "do_" + self.args.command)()

    def given(self) -> Dict[str, Any]:
        out = {name: getattr(self.args, name, None) for name in inputs.OPTIONS}
        after = getattr(self.args, "after", None)
        if after:
            if out["page"]:
                raise BadInput("after_and_page")
            out["page"] = self.next_page(after, out)
        return out

    def next_page(self, ref: str, given: Dict[str, Any]) -> Any:
        """The page token is about a thousand characters long, so nobody should have to copy it."""
        where = inputs.marketplaces(given["marketplaces"]) if given["marketplaces"] else []
        if len(where) > 1:
            raise BadInput("after_needs_one")
        data = self.client.ask("GET", f"/v1/lookups/{self.remote(ref)[0]}").data
        several = data.get("marketplaces")
        part = next((p for p in several if p.get("name") in where), {}) if isinstance(several, list) else data
        if part.get("next_page") is None:
            raise BadInput("after_nothing", ref=clean(ref))
        return part["next_page"]

    def from_list(self, name: str, action: Optional[str]) -> Request:
        request = inputs.from_file(name, self.args.format, action, self.given())
        if KEY_LIKE.search(json.dumps(request.body)):
            raise BadInput("key_in_file")
        return request

    def do_quote(self) -> Out:
        args = self.args
        if args.file and args.target or not args.file and not args.action:
            raise BadInput("one_of_target_file")
        request = self.from_list(args.file, args.action) if args.file else inputs.single(args.action, args.target, self.given())
        quote = self.orders.quote(request)
        for line, value in request.doubts:
            self.tell("rounded_id", line=line, value=value)
        out = Out("quoted", lines=self.quote_lines(request, quote), result=quote.raw, credits={"quoted": quote.credits})
        if type(quote.raw.get("credits_left")) is int:
            out.credits["left"] = quote.raw["credits_left"]
        return out

    def do_run(self) -> Out:
        return self.buy(inputs.single(self.args.action, self.args.target, self.given()))

    def do_batch(self) -> Out:
        return self.buy(self.from_list(self.args.file, self.args.action))

    def do_shop(self) -> Out:
        args, say = self.args, self.say
        request = inputs.shopping(args.words, args.mode, args.intent, args.marketplaces)
        if not args.quote_only:
            return self.present(self.plans.buy(request, lambda quote, last: self.approve(request, quote, last), args.max_credits), fresh=True)
        self.client.need_key()
        quote = self.plans.quote(request)
        out = Out("quoted", lines=self.quote_lines(request, quote), result=quote.raw, credits={"quoted": quote.credits})
        if quote.short:
            out.message = say("cannot_run", why=say.pick(ERRORS, quote.short))
        if type(quote.raw.get("credits_left")) is int:
            out.credits["left"] = quote.raw["credits_left"]
        return out

    def buy(self, request: Request) -> Out:
        return self.present(self.orders.buy(request, lambda quote, last: self.approve(request, quote, last)), fresh=True, lookups=request.lookups)

    def do_get(self) -> Out:
        self.client.need_key()
        plan = self.plan_of(self.args.ref)
        if plan and plan.state == "shown" and not NUMBER.fullmatch(self.args.ref):      # finished, so asking for it again buys nothing
            return self.present(self.plans.go_on(plan))
        remote, order = self.remote(self.args.ref)
        return self.present(self.orders.follow(remote, order))

    def do_resume(self) -> Out:
        """An order that never arrived is reported, not sent again. Only a shopping plan is continued, as it was approved."""
        say, ref = self.say, self.args.ref
        self.client.need_key()
        if not ref:
            mine = [o for o in self.record.all() if o.open and o.account == self.record.who]
            if not mine:
                return Out("finished", lines=[say("nothing_open")])
            if len(mine) > 1:
                return Out("not_understood", message=say("choose_order"), lines=self.order_table(mine), say_next=True, next=[f"fonsuma resume {o.key}" for o in mine], result={"orders": [self.order_facts(o) for o in mine]})
            ref = mine[0].key
        plan = self.plan_of(ref)
        if plan and plan.state in ("sent", "accepted", "shown"):
            return self.present(self.plans.go_on(plan))
        if plan and plan.state == "dropped":
            raise Stop("plan_dropped", order=plan)
        remote, order = self.remote(ref)
        return self.present(self.orders.follow(remote, order))

    def plan_of(self, ref: str) -> Optional[journal.Order]:
        """The shopping plan that a number belongs to, its own or that of one of its parts."""
        order = self.known(ref)
        return order if order and order.kind == "plan" else None

    def plan_hint(self, order: journal.Order) -> str:
        """How to go on with a plan. Until its end that can still cost something, afterwards it only shows what there is."""
        return self.say("plan_next", order=order.key, until=show.clock(order.until)) if time.time() < (order.until or 0) else self.say("plan_later", order=order.key)

    def console(self, page: str) -> str:
        return f"{SITE}{'/zh' if self.say.lang == 'zh' else ''}/console/{page}"

    def plan_status(self, order: journal.Order) -> Out:
        """How far a plan is, read from its parts. Repeating its own request would tell more, but also take it further."""
        say = self.say
        remote, _ = self.remote(order.key)
        self.line = 1      # nobody waits here, so nothing is said about waiting
        search = self.orders.follow(remote, order, wait=0)
        if search.error or show.gone(search.data):
            return self.present(search)
        mode, step, used = json.loads(order.body or "{}").get("mode"), "searching", search.credits
        if search.final:
            step = "searched" if mode == "deep" and order.open and time.time() < (order.until or 0) else "completed"
        if search.final and order.details:
            data = self.client.ask("GET", f"/v1/batches/{order.details}").data
            step = "analyzing" if data.get("status") == "running" else "completed"
            used = (used or 0) + (whole_number(data.get("credits_used")) or 0)
        parts = [{k: p.get(k) for k in ("name", "status", "count")} for p in listing(search.data.get("marketplaces"))]
        out = Out("finished" if step == "completed" else "running", order=order.key, remote=remote, details=order.details or "", next=[f"fonsuma resume {order.key}"], say_next=True,
                  lines=[say(f"plan_{step}", order=order.key), "", *self.parts_table(parts), ""], credits={"approved": order.quoted, **({"used": used} if used is not None else {})},
                  result={"plan_id": order.key, "mode": mode, "status": step, **({"marketplaces": parts} if parts else {})})
        return out

    def parts_table(self, parts: List[Dict[str, Any]]) -> List[str]:
        say = self.say
        return show.table([say("h_marketplace"), say("h_state"), say("h_results")], [[str(p["name"]), say.pick(STATES, p["status"]), number(p["count"])] for p in parts]) if parts else []

    def do_status(self) -> Out:
        say = self.say
        if not self.args.ref:
            data = self.client.ask("GET", "/v1/status").data
            rows = [x for x in data.get("endpoints") or [] if isinstance(x, dict)]
            body = show.table([say(h) for h in ("h_lookup", "h_marketplace", "h_status", "h_typical", "h_slow", "h_answered")],
                              [[str(x.get("action", "")), str(x.get("marketplace", "")), self.works(x.get("status")), number(x.get("typical_seconds", "")), number(x.get("slow_seconds", "")),
                                f"{x['answered']:.0%}" if type(x.get("answered")) in (int, float) else ""] for x in rows])
            return Out("finished", lines=[*body, "", say("checked_at", when=show.local(data.get("checked_at")))], result=data)
        self.client.need_key()
        plan = self.plan_of(self.args.ref)
        if plan and not NUMBER.fullmatch(self.args.ref):
            return self.plan_status(plan)
        remote, order = self.remote(self.args.ref)
        if is_batch(remote):
            data = self.client.ask("GET", f"/v1/batches/{remote}").data
            running = data.get("status") == "running"
            facts = {k: data.get(k) for k in ("batch_id", "status", "total", "done", "failed", "credits_used", "credits_reserved", "created_at", "finished_at") if data.get(k) is not None}
            lines = [say("working", remote=remote, done=data.get("done"), total=data.get("total")), say("used", used=number(data.get("credits_used", 0)))]
            out = Out("running" if running else "finished", lines=lines + ["", *show.batch_text(say, data.get("lookups") or [])], result=facts, credits={"used": data.get("credits_used")})
        else:
            r = self.orders.follow(remote, order, wait=0)
            out = self.present(r)
            parts = [{k: p.get(k) for k in ("name", "status", "count")} for p in listing(r.data.get("marketplaces"))]
            out.result = {"lookup_id": remote, "status": "finished" if r.final else "running", "results": show.results(r.data) if r.final else None, **({"marketplaces": parts} if parts else {})}
            out.lines = out.lines[:1] + (["", *self.parts_table(parts)] if parts else [])
        out.remote, out.order, out.shown = remote, order.key if order else "", False
        if out.state == "running":
            out.next = [f"fonsuma resume {remote}"]
        return out

    def works(self, status: Any) -> str:
        return self.say({"ok": "s_available", "unavailable": "s_unavailable"}[status]) if status in ("ok", "unavailable") else clean(status or "")

    def order_facts(self, o: journal.Order) -> Dict[str, Any]:
        return {"order": o.key, "state": {"sent": "unconfirmed"}.get(o.state, o.state), "lookup": o.label, "approved": o.quoted, "credits_used": o.credits,
                **({("batch_id" if is_batch(o.remote) else "lookup_id"): o.remote} if o.remote else {}), **({"batch_id": o.details} if o.details else {}), "sent_at": int(o.created), **({"ends_at": int(o.until)} if o.until else {})}

    def order_table(self, orders: List[journal.Order]) -> List[str]:
        say = self.say
        return show.table([say(h) for h in ("h_order", "h_when", "h_state", "h_credits", "h_number", "h_what")],
                          [[o.key, show.ago(say, o.created), say.pick(STATES, o.state), number(o.credits) if o.credits is not None else "", o.remote or "", o.label] for o in orders], (5,), (1, 3))

    def do_find(self) -> Out:
        say, ref = self.say, self.args.ref
        if not ref:
            orders = self.record.all()
            return Out("finished", lines=self.order_table(orders) if orders else [say("no_orders")], result={"orders": [self.order_facts(o) for o in orders]})
        self.client.need_key()
        key, order = self.key_of(ref)
        if order and order.kind == "plan":
            out = self.plan_status(order)
            out.state = "accepted" if out.state in ("running", "finished") else out.state
            return out
        found = self.sure(key, lambda: self.orders.ask(key))
        if order and order.open:
            if found.state == "accepted":
                self.record.accepted(key, found.remote)
            elif found.state == "closed":
                self.record.settled(key, "closed", 0)
        if found.state == "accepted":
            state = str(found.raw.get("state") or "")
            return Out("accepted", order=key, remote=found.remote, result=found.raw, credits={"used": found.credits},
                       lines=[say("accepted_lookup", order=key, remote=found.remote), *show.pairs([(say("h_state"), say.pick(STATES, state)), (say("h_credits"), number(found.credits) if found.credits is not None else "")])],
                       next=[f"fonsuma {'resume' if state in ('running', 'queued') else 'get'} {found.remote}"], say_next=True)
        if found.state == "closed":
            return Out("closed", message=say("closed", order=key), order=key)
        if found.state == "deleted":
            raise Stop("deleted", order=order, key=key)
        return Out("unconfirmed", message=say("not_received", order=key), order=key, next=[f"fonsuma find {key}", f"fonsuma cancel {key}"], say_next=True)

    def do_missing(self) -> Out:
        say = self.say
        self.client.need_key()
        remote, _ = self.remote(self.args.ref)
        data = self.client.ask("GET", f"/v1/{'batches' if is_batch(remote) else 'lookups'}/{remote}/missing").data
        lookups = [x for x in data.get("lookups") or [] if isinstance(x, dict) and x.get("action") in ACTIONS]
        if len(lookups) != len(data.get("lookups") or []):
            raise NoReply("unknown lookups")
        if not lookups:
            return Out("finished", lines=[say("nothing_missing", remote=remote)], result=data, remote=remote)
        if self.args.run:
            return self.buy(inputs.several(lookups))
        reasons = data.get("reasons") or []
        why = [r.get("reason") or r.get("code") if isinstance(r, dict) else r for r in reasons] + [""] * len(lookups)
        body = show.table([say(h) for h in ("h_line", "h_what", "h_why")], [[str(i + 1), inputs.describe(x, 200), say.pick(REASONS, why[i])] for i, x in enumerate(lookups)], (1,))
        credits, cost = data.get("credits"), []
        if type(credits) is int and type(data.get("usd")) in (int, float):
            cost = show.pairs([(say("cost"), say("cost_value", credits=number(credits), usd=usd(data["usd"])))])
        return Out("finished", lines=[say("missing_head", delivered=number(data.get("delivered", 0)), count=len(lookups), remote=remote), "", *body, "", *cost, say("missing_next", remote=remote)], result=data, remote=remote,
                   credits={"quoted": credits}, next=[f"fonsuma missing {remote} --run"])

    def do_cancel(self) -> Out:
        say, ref = self.say, self.args.ref
        self.client.need_key()
        plan = self.plan_of(ref)
        if plan and not plan.details:
            return self.cancel_plan(plan)
        if plan:
            ref = plan.details or ref      # all that can still be stopped
        if NUMBER.fullmatch(ref):
            order, remote = self.known(ref), ref      # type: Tuple[Optional[journal.Order], Optional[str]]
            key = order.key if order else ""
        else:
            key, order = self.key_of(ref)
            remote = order.remote if order else None
        if order and order.state in ("refused", "closed", "deleted"):
            return Out("finished", lines=[say({"refused": "was_refused", "deleted": "deleted_cleared"}.get(order.state, "closed"), order=order.key)], order=order.key)
        if not remote:
            found = self.sure(key, lambda: self.orders.ask(key))
            if found.state == "deleted" and order:
                return self.clear(order)
            if found.state == "deleted":
                raise Stop("deleted", key=key)
            found = self.sure(key, lambda: self.orders.close(key))
            if found.state == "closed":
                if order:
                    self.record.settled(key, "closed", 0)
                return Out("finished", lines=[say("closed", order=key)], order=key, credits={"used": 0})
            remote = found.remote
            if order:
                self.record.accepted(key, remote)
            self.tell("accepted_lookup", order=key, remote=remote)
        if is_batch(remote) and self.client.ask("GET", f"/v1/batches/{remote}").data.get("status") == "running":
            return self.stop(remote, key)
        if order and order.open and self.gone(remote):
            return self.clear(order)
        if is_batch(remote):
            return Out("finished", lines=[say("nothing_to_stop", remote=remote)], order=key, remote=remote, next=[f"fonsuma get {remote}"])
        return Out("refused", message=say("cannot_stop", remote=remote), order=key, remote=remote, next=[f"fonsuma get {remote}"])

    def stop(self, remote: str, key: str) -> Out:
        """What a batch has not started yet is dropped, and not charged."""
        data = self.client.ask("DELETE", f"/v1/batches/{remote}").data
        dropped = sum(1 for x in data.get("lookups") or [] if (x.get("error") or {}).get("code") == "cancelled")
        total = data.get("total") or 0
        return Out("finished", lines=[self.say("stopped", remote=remote, done=total - dropped, total=total)], order=key, remote=remote, credits={"used": data.get("credits_used")},
                   result={k: v for k, v in data.items() if k != "lookups"}, next=[f"fonsuma resume {remote}"])

    def gone(self, remote: str) -> bool:
        """Whether a result was deleted at Fonsuma. Without an answer nothing is assumed."""
        path = f"/v1/{'batches' if is_batch(remote) else 'lookups'}/{remote}"
        try:
            return show.gone(self.client.ask("GET", path, query={"results": "true"} if is_batch(remote) else None).data)
        except (NotSent, NoReply, Refused):
            return False

    def clear(self, order: journal.Order) -> Out:
        """An order that was handled and whose record was deleted stands in the way of the same request until the customer
        gives it up, so that nothing is paid for twice by accident."""
        say = self.say
        self.record.settled(order.key, "deleted", None)
        return Out("finished", lines=[say.sentences(say("deleted", order=order.key, billing=self.console("credits")), say("deleted_cleared", order=order.key))], order=order.key, remote=order.remote or "")

    def cancel_plan(self, order: journal.Order) -> Out:
        """Fonsuma cannot close a plan. But it only takes the next step when it is asked to, so not asking again is enough.
        Asking whether it ran could start it, so that is never done here."""
        say, key, out = self.say, order.key, Out("finished", order=order.key, remote=order.remote or "")
        if order.open and order.remote and self.gone(order.remote):
            return self.clear(order)
        if not order.open:
            out.lines = [say({"refused": "was_refused", "dropped": "plan_dropped", "deleted": "deleted_cleared"}.get(order.state, "nothing_to_stop"), order=key, remote=key)]
        elif order.remote and json.loads(order.body or "{}").get("mode") != "deep":      # one search, and it has begun
            out.state, out.message, out.next = "refused", say("cannot_stop", remote=order.remote), [f"fonsuma resume {key}"]
        elif not order.remote and order.until:      # it is 0 once Fonsuma could not say what became of it
            out.state, out.next = "unconfirmed", [f"fonsuma resume {key}"]
            out.message = say("plan_not_closed" if time.time() < order.until else "plan_has_ended", order=key, until=show.clock(order.until))
        else:
            self.record.settled(key, "dropped", None)
            out.lines = [say.sentences(say("plan_dropped", order=key), say("plan_search_kept", remote=order.remote) if order.remote else "")]
        return out

    def do_export(self) -> Out:
        args, say = self.args, self.say
        self.client.need_key()
        target = Path(args.output).expanduser() if args.output else None
        kind = args.format or {".jsonl": "jsonl", ".ndjson": "jsonl", ".md": "md"}.get(target.suffix.lower() if target else "", "csv")
        if target and target.exists() and not args.overwrite:
            raise BadInput("file_exists", name=args.output)
        remote, _ = self.remote(args.ref)
        path = f"/v1/{'batches' if is_batch(remote) else 'lookups'}/{remote}"
        fields = ",".join(f for f in re.split(r"[\s,，]+", args.fields or "") if f)
        reply = self.client.ask("GET", path, query={"format": kind, **({"fields": fields} if fields else {})}, raw=True)
        try:
            if "json" in reply.headers.get("content-type", "") and kind != "jsonl":
                raise ValueError("JSON")
            content = {"csv": sheet.safe_csv, "jsonl": sheet.safe_jsonl, "md": lambda raw: raw}[kind](reply.raw)
        except (ValueError, sheet.csv.Error):
            raise Stop("not_a_file", format=kind) from None
        content = hide(content.decode("utf-8")).encode("utf-8")
        out = Out("finished", remote=remote, shown=True)
        if target:
            try:
                sheet.save(target, content, args.overwrite)
            except FileExistsError:
                raise BadInput("file_exists", name=args.output) from None
            except OSError as error:
                raise BadInput("no_file", name=args.output, why=error.strerror or type(error).__name__) from None
            out.lines, out.result = [say("saved", name=args.output)], {"file": str(target.absolute()), "format": kind, "bytes": len(content)}
        elif self.json:
            out.result = {"format": kind, "text": content.decode("utf-8-sig")}
        else:
            out.raw = content
        return out

    def do_credits(self) -> Out:
        say, data = self.say, self.client.ask("GET", "/v1/credits").data
        key = mapping(data.get("key"))
        rows = [(say("balance"), say("balance_value", credits=number(data.get("credits", "")))), (say("held"), number(data.get("held", ""))), (say("used_month"), number(data.get("used_this_month", "")))]
        rows += [(say("expires"), say("expires_value", credits=number(x.get("credits")), when=show.local(x.get("at")))) for x in data.get("expires") or [] if isinstance(x, dict)]
        rows.append((say("key_daily"), say("key_daily_value", limit=number(key["daily_limit"]), used=number(key.get("used_24h", 0))) if key.get("daily_limit") is not None else say("no_limit")))
        if "total_limit" in key:
            rows.append((say("key_total"), say("key_total_value", limit=number(key["total_limit"]), used=number(key.get("total_used", 0))) if key["total_limit"] is not None else say("no_limit")))
        if key.get("expires_at"):
            rows.append((say("key_expires"), show.local(key["expires_at"])))
        if "marketplaces" in key:
            rows.append((say("key_markets"), markets(say, key["marketplaces"]) if key["marketplaces"] else say("everything")))
        return Out("finished", lines=show.pairs(rows), result=data, credits={"left": data.get("credits")})

    def do_capabilities(self) -> Out:
        say, args = self.say, self.args
        data = self.client.ask("GET", "/v1/capabilities", auth="no").data
        rows = []
        for action, a in (data.get("actions") or {}).items():
            for name, m in (a.get("marketplaces") or {}).items():
                if args.action in (None, action) and args.marketplace in (None, name):
                    rows.append([action, name, number(m.get("credits", "")), number(m.get("per", "")), self.works(m.get("status")), number(m.get("typical_seconds", "")), number(m.get("slow_seconds", ""))])
        most = mapping(data.get("limits"))
        body = show.table([say(h) for h in ("h_lookup", "h_marketplace", "h_credits", "h_per", "h_status", "h_typical", "h_slow")], rows)
        return Out("finished", result=data, lines=[*body, "", *([say("limits_line", limit=most["limit"], batch=most["batch"])] if "limit" in most and "batch" in most else []), say("checked_at", when=show.local(data.get("checked_at")))])

    def do_check(self) -> Out:
        say, args = self.say, self.args
        links = [x.strip() for x in args.links if x.strip()]
        if args.file:
            try:
                raw = Path(args.file).expanduser().read_bytes()[:inputs.MOST_BYTES]
            except OSError as error:
                raise BadInput("no_file", name=args.file, why=error.strerror or type(error).__name__) from None
            links += [x.strip() for x in inputs._decode(raw).splitlines() if x.strip() and not x.lstrip().startswith("#")]
        if not links:
            raise BadInput("empty_file")
        if any(KEY_LIKE.search(x) for x in links):
            raise BadInput("key_in_file")
        found: List[Dict[str, Any]] = []
        for at in range(0, len(links), 50):
            some = links[at:at + 50]
            data = self.client.ask("POST", "/v1/check", {"links": some, **({"resolve": True} if args.resolve else {})}, auth="need" if args.resolve else "no").data
            if not isinstance(data.get("links"), list) or len(data["links"]) != len(some):
                raise NoReply("the answer does not match the links")
            found += data["links"]
        rows = [[say(f"s_{x.get('status')}") if f"s_{x.get('status')}" in TEXT else clean(x.get("status")), str(x.get("marketplace") or ""), say(f"s_{x['kind']}") if x.get("kind") in ("product", "shop") else "",
                 str(x.get("id") or ""), ", ".join(x.get("actions") or []), str(x.get("input") or "")] for x in found]
        good = all(x.get("status") == "ok" for x in found)
        return Out("finished" if good else "incomplete", result={"links": found}, lines=show.table([say(h) for h in ("h_status", "h_marketplace", "h_kind", "h_id", "h_for", "h_input")], rows, (0, 4, 5), (2,)))

    # ---------- endings that are not results ----------
    def stopped(self, e: Stop) -> Out:
        say, order, facts = self.say, e.order, dict(e.facts)
        key = order.key if order else str(facts.pop("key", ""))
        out = Out("refused", order=key, remote=str(facts.pop("remote", "") or (order.remote if order else "") or ""))
        if e.error:
            out.error = e.error.facts
        if e.what in ("approval_needed", "declined", "over_limit", "some_cannot_run", "none_can_run", "cannot_run") and hasattr(self, "quoted"):
            out.result, out.credits = self.quoted.raw, {"quoted": self.quoted.credits}
        if e.what == "approval_needed":
            command = self.again(["--yes", "--max-credits", str(self.quoted.credits), *facts["add"]])
            out.state, out.message, out.next, out.say_next = "approval_needed", say("approval_needed"), [command], True
        elif e.what in ("declined", "over_limit"):
            out.state, out.message = e.what, say(e.what, **facts)
        elif e.what in ("some_cannot_run", "none_can_run"):
            out.state, out.message = "not_understood", say(e.what)
        elif e.what == "cannot_run":
            out.message = say("cannot_run", why=say.pick(ERRORS, e.error.code) if e.error and e.error.code in ERRORS else clean(e.error.code if e.error else ""))
        elif e.what == "refused":
            assert e.error
            code, ref = e.error.code, getattr(self.args, "ref", None)
            out.state = "closed" if code in ("request_closed", *CHANGED) else "not_understood" if code in NOT_UNDERSTOOD else "nothing_found" if code in EMPTY else "running" if code == "still_running" else "refused"
            out.message = say.pick(ERRORS, code) if code in NEVER_RAN else say("not_found_here", remote=clean(ref)) if code == "not_found" and ref else say.sentences(show.explain(self.say, code, e.error.message), say("wait_hint", seconds=int(e.error.wait)) if e.error.wait else "")
            if out.state == "running" and ref:
                out.next = [f"fonsuma resume {ref}"]
            if order and order.open:
                out.message, out.next = say.sentences(out.message, say("still_open", order=key)), [f"fonsuma resume {key}"]
                out.state = "unconfirmed" if order.kind == "plan" else out.state      # an earlier request may still have started it
        elif e.what in ("closed", "was_refused", "plan_dropped"):
            out.state, out.message = "closed", say(e.what, order=key)
        elif e.what == "deleted":      # not the same as closed: it may have been charged, and nothing is bought in its place
            out.state, out.message = "deleted", say("deleted", order=key, billing=self.console("credits"))
            if order and order.open:
                out.message, out.next = say.sentences(out.message, say("deleted_next", order=key)), [f"fonsuma cancel {key}"]
        elif order and order.kind == "plan" and e.what in ("unconfirmed", "plan_silent", "plan_above_limit", "plan_other_key", "plan_lost"):
            what = e.what
            if what == "unconfirmed" and time.time() >= (order.until or 0):
                what = "plan_has_ended" if order.until else "plan_lost"
            out.state = "running" if what == "plan_silent" else "unconfirmed"
            out.message = say(what, order=key, until=show.clock(order.until), history=self.console("history"), **{k: number(v) for k, v in facts.items()})
            if what in ("unconfirmed", "plan_silent"):
                out.message = say.sentences(out.message, self.plan_hint(order))
            out.next = [] if what == "plan_other_key" else [f"fonsuma {'cancel' if what == 'plan_lost' else 'resume'} {key}"]
        elif e.what in ("unconfirmed", "unchecked"):
            out.state, out.next = "unconfirmed", [f"fonsuma resume {key}", f"fonsuma cancel {key}"]
            out.message = say.sentences(say(e.what, order=key, **facts), say("unconfirmed_next", order=key))
        elif e.what == "lost_contact":
            out.state, out.message, out.next = "running", say("lost_contact", remote=out.remote, why=facts.get("why", "")), [f"fonsuma resume {out.remote}"]
        else:
            out.state, out.message = "offline", say(e.what, **facts)
        return out

    def again(self, more: List[str]) -> str:
        """This command, ready to be copied, with an approval added."""
        kept, skip = [], False
        for word in self.argv:
            if skip or word == "--max-credits":
                skip = not skip
            elif not word.startswith("--max-credits="):
                kept.append(word)
        return " ".join(map(shlex.quote, ["fonsuma", *kept, *more]))

    def finish(self, out: Out) -> int:
        code = EXIT[out.state]
        self.wipe()
        if self.json:
            body: Dict[str, Any] = {"state": out.state, "exit_code": code}
            if out.message:
                body["message"] = out.message
            if out.order:
                body["order"] = out.order
            if out.remote:
                body["batch_id" if is_batch(out.remote) else "lookup_id"] = out.remote
            if out.details:
                body["batch_id"] = out.details
            body.update({k: v for k, v in (("credits", out.credits), ("error", out.error), ("notes", out.notes), ("next", out.next), ("messages", self.told)) if v})
            if out.result is not None:
                body["result"] = show.without_tokens(out.result) if out.foreign else out.result
                if out.foreign:
                    body["about"] = self.say("data_only")
            put_json(body)
        elif out.raw is not None:
            sys.stdout.buffer.write(out.raw)
        else:
            text = [*out.lines, *([""] if out.lines and out.message else []), *([out.message] if out.message else [])]
            ending = [f"  {command}" for command in out.next if out.say_next]
            bad = out.state not in ("finished", "quoted", "accepted", "incomplete", "nothing_found", "running")
            print(hide("\n".join([*text, *ending])), file=sys.stderr if bad else sys.stdout)
        sys.stdout.flush()
        if out.shown:
            try:
                if out.plan:
                    self.record.settled(out.order, "shown", out.credits.get("used"))
                else:
                    self.record.shown(out.remote, out.credits.get("used"))
            except journal.Unusable as error:
                print(self.say("record_lost", why=error, order=out.order or out.remote), file=sys.stderr)
        return code


def guarded(run: Run) -> Out:
    """Turns every expected trouble into an answer that says whether anything was bought."""
    say = run.say
    try:
        return run.go()
    except Stop as error:
        return run.stopped(error)
    except Refused as error:
        return run.stopped(Stop("refused", error=error))
    except NotSent as error:
        return Out("offline", message=say("offline", why=say("certificate") if str(error) == "certificate" else error))
    except NoReply as error:
        return Out("offline", message=say.sentences(say("no_answer_free", why=error), say("support")))
    except journal.Unusable as error:
        return Out("not_understood", message=say("record_unusable", path=run.record.path, why=error))
    except ODD as error:
        if run.orders.current and run.orders.current.open:
            raise
        at = traceback.extract_tb(error.__traceback__)[-1]
        return Out("offline", message=say.sentences(say("no_answer_free", why=say("odd_reply", where=f"{Path(at.filename).name}:{at.lineno}")), say("support")))


def describe_input(say: Words, error: BadInput) -> str:
    facts = {k: describe_input(say, v) if isinstance(v, BadInput) else clean(v) for k, v in error.facts.items()}
    return say(error.what, **facts)


