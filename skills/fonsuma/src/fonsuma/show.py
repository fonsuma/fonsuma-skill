"""Readable text for people, and the notes that belong to a result in every form.

Sellers write the titles and buyers write the reviews. Before any of it reaches a terminal, control characters are
removed, so that a title cannot move the cursor, change colors or hide text.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import re
import shutil
import sys
import time
import unicodedata
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from .client import listing, mapping, texts
from .inputs import SPEC, describe
from .words import ERRORS, FIELDS, PRICES, REASONS, SIGNALS, STATES, WITH_FACTS, Words

LISTS = ("items", "reviews", "questions", "factories", "offers", "skus", "keywords")
COLUMNS = {
    "items": ("marketplace", "id", "price", "price_type", "coupon_price", "min_order", "sold", "title", "shop_name"),
    "offers": ("id", "price", "sold_30d", "dropship_30d", "repeat_rate", "title", "shop_name"),
    "skus": ("id", "price", "price_type", "in_stock", "name"),
    "reviews": ("rating", "positive", "posted_at", "option", "text", "later_comment"),
    "questions": ("asked_at", "question", "answers"),
    "factories": ("name", "city", "area_m2", "employees", "repeat_rate", "makes", "url"),
    "keywords": ("marketplace", "rank", "keyword"),
}
DROP = ("sold", "min_order", "shop_name", "dropship_30d", "repeat_rate", "makes", "employees", "area_m2", "later_comment", "option")      # left out first in a narrow window
LONG = {"title", "text", "later_comment", "question", "answers", "makes", "name", "option", "shop_name", "input", "note", "what"}      # may be shortened, numbers and links never are
NOT_FACTS = {"lookup_id", "credits_used", "credits_left", "missing_fields", "missing_counts", "incomplete", "checks", "from_second_source", "currency", "status", "options", "price_tiers"}
# What to say about a recommended product, in this order. The rest is in the JSON.
PICK = ("marketplace", "id", "shop_name", "price", "price_type", "price_per_piece", "price_per_gram", "coupon_price", "condition", "min_order", "sold_count", "repeat_rate", "shop_sold_count",
        "brand", "model", "origin", "volume_ml", "details", "in_stock", "delivery_note", "shipping_estimate_text", "url")
_CONTROL = re.compile("[\x00-\x1f\x7f-\x9f\u200b-\u200f\u2028-\u202e\u2060-\u2069\ufeff\ud800-\udfff]+")


# ---------- characters ----------
def clean(value: Any) -> str:
    return " ".join(_CONTROL.sub(" ", str(value)).split())


def width(text: str) -> int:
    return sum(0 if unicodedata.combining(c) else 2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text)


def cut(text: str, most: int) -> str:
    if width(text) <= most:
        return text
    out, used = "", 0
    for c in text:
        used += width(c)
        if used > most - 1:
            break
        out += c
    return out.rstrip() + "…"


def pad(text: str, size: int) -> str:
    return text + " " * max(0, size - width(text))


def room() -> int:
    return max(60, shutil.get_terminal_size((160, 40)).columns) if sys.stdout.isatty() else 160


def table(head: Sequence[str], rows: Sequence[Sequence[str]], shrink: Iterable[int] = (), drop: Iterable[int] = ()) -> List[str]:
    """Columns side by side. In a narrow window the ones in ``shrink`` are shortened, and if that is not enough, the ones
    in ``drop`` are left out. Numbers and links are never shortened."""
    rows = [[clean(c) for c in row] for row in rows]
    size = [max([width(h), *(width(r[i]) for r in rows)]) for i, h in enumerate(head)]
    least = [max(10, width(h)) if i in set(shrink) else size[i] for i, h in enumerate(head)]
    out = next((i for i in drop if sum(min(a, b) for a, b in zip(size, least)) + 2 * (len(size) - 1) > room()), None)
    if out is not None:
        def without(row: Sequence[str]) -> List[str]:
            return [c for i, c in enumerate(row) if i != out]
        return table(without(head), [without(r) for r in rows], [i - (i > out) for i in shrink if i != out], [i - (i > out) for i in drop if i != out])
    may = [i for i in shrink if size[i] > least[i]]
    while may and sum(size) + 2 * (len(size) - 1) > room():
        widest = max(may, key=lambda i: size[i] - least[i])
        if size[widest] <= least[widest]:
            break
        size[widest] -= 1
    lines = [[pad(cut(c, size[i]) if i in may else c, size[i]) for i, c in enumerate(row)] for row in [list(head), ["─" * s for s in size], *rows]]
    return ["  ".join(line).rstrip() for line in lines]


def pairs(rows: Iterable[Tuple[str, str]]) -> List[str]:
    rows = [(a, b) for a, b in rows if b != ""]
    most = max((width(a) for a, _ in rows), default=0)
    return [f"  {pad(a, most)}  {b}" for a, b in rows]


# ---------- values ----------
def number(value: Any) -> str:
    return f"{value:,}" if type(value) is int else str(value)


def usd(value: float) -> str:
    return f"${value:,.2f}" if abs(value * 100 - round(value * 100)) < 1e-9 else f"${value:,.3f}"


def moment(value: Any) -> Optional[datetime]:
    try:
        when = datetime.fromisoformat(re.sub(r"(\.\d{3})\d*", r"\1", str(value)).replace("Z", "+00:00"))
    except ValueError:
        return None
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


def local(value: Any, short: bool = False) -> str:
    when = moment(value)
    return when.astimezone().strftime("%H:%M" if short else "%Y-%m-%d %H:%M") if when else clean(value)


def clock(when: Optional[float]) -> str:
    return time.strftime("%H:%M", time.localtime(when)) if when else ""


def ago(say: Words, since: float) -> str:
    minutes = int(max(0.0, time.time() - since) // 60)
    if minutes < 1:
        return say("just_now")
    return say("minutes_ago", n=minutes) if minutes < 60 else say("hours_ago", n=minutes // 60) if minutes < 1440 else say("days_ago", n=minutes // 1440)


def market(say: Words, name: Any) -> str:
    return next((m["zh" if say.lang == "zh" else "en"] for m in SPEC["marketplaces"] if m["name"] == name), clean(name or ""))


def way(say: Words, group: str, name: Any) -> str:
    """One of the ways to shop, with the word that is typed for it: Second-hand (used)."""
    known = SPEC["shopping"][group].get(name) if isinstance(name, str) else None
    return f"{known['zh']}（{name}）" if known and say.lang == "zh" else f"{known['en']} ({name})" if known else clean(name or "")


def field_name(say: Words, name: Any) -> str:
    """A field inside a sentence: coupon price, 券后价."""
    label = FIELDS[name][1] if say.lang == "zh" and name in FIELDS else clean(name).replace("_", " ")
    return re.sub(r"（.*）$", "", label)


def markets(say: Words, names: Iterable[Any]) -> str:
    return say.join(market(say, n) for n in names)


def value(say: Words, v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return say("yes" if v else "no")
    if isinstance(v, float) and v == int(v):
        return str(int(v))
    if isinstance(v, list):
        return "; ".join(value(say, x) for x in v)
    if isinstance(v, dict):
        return ", ".join(f"{k}: {value(say, x)}" for k, x in v.items() if x not in (None, "", []))
    return str(v)


def cell(say: Words, row: Dict[str, Any], name: str) -> str:
    if name == "price":
        low, high = row.get("price"), row.get("price_max")
        if low is None:
            return value(say, row.get("price_display"))
        return value(say, low) + (f"–{value(say, high)}" if type(high) in (int, float) and high != low else "")
    if name == "sold":
        return value(say, row.get("sold_label") or row.get("sold_count"))
    if name in ("sold_30d", "dropship_30d"):
        return value(say, row.get(name) if row.get(name) is not None else row.get(f"{name}_label"))
    if name == "marketplace":
        return clean(row.get(name) or "")      # as it is typed after --marketplaces
    if name == "price_type":
        return say.pick(PRICES, row[name]) if row.get(name) else ""
    if name == "delivery_scope" and row.get(name) == "default":
        return say("default_region")
    if name in ("fetched_at", "collected_at") and re.search(r"T.*(Z|[+-]\d\d:\d\d)$", str(row.get(name))):
        return local(row[name])
    if name == "answers":
        return " | ".join(value(say, a.get("text")) for a in row.get(name) or [] if isinstance(a, dict))
    return value(say, row.get(name))


def explain(say: Words, code: Any, message: Any = "") -> str:
    """What went wrong. Fonsuma answers in English, so in Chinese its sentence is only added where it has facts."""
    own, theirs = say.pick(ERRORS, code) if code in ERRORS else "", clean(message or "")
    if say.lang == "en" or not own:
        return theirs or own or str(code)
    return f"{own.rstrip('。')}（{theirs.rstrip('.')}）。" if theirs and code in WITH_FACTS else own


# ---------- results ----------
def rows_of(data: Dict[str, Any]) -> Tuple[Optional[str], List[Dict[str, Any]]]:
    for name in LISTS:
        if isinstance(data.get(name), list):
            return name, [r for r in data[name] if isinstance(r, dict)]
    return None, []


def results(data: Dict[str, Any]) -> int:
    """How many results there are. A single product, shop or summary counts as one."""
    name, rows = rows_of(data)
    return len(rows) if name else int(any(k not in NOT_FACTS and k not in ("marketplace", "fetched_at") for k in data))


def rows_table(say: Words, name: str, rows: List[Dict[str, Any]]) -> List[str]:
    columns = [c for c in COLUMNS[name] if any(cell(say, r, c) for r in rows)] or list(COLUMNS[name][:2])
    return table([say.pick(FIELDS, c) for c in columns], [[cell(say, r, c) for c in columns] for r in rows], [i for i, c in enumerate(columns) if c in LONG],
                 [columns.index(c) for c in DROP if c in columns])


def lookup_text(say: Words, data: Dict[str, Any]) -> List[str]:
    name, rows = rows_of(data)
    if name:
        return rows_table(say, name, rows) if rows else []
    out = pairs((say.pick(FIELDS, k), cut(clean(market(say, v) if k == "marketplace" else cell(say, data, k)), 200))
                for k, v in data.items() if k not in NOT_FACTS and k != "price_max" and v not in (None, "", []))
    for part in ("options", "price_tiers"):
        many = [r for r in data.get(part) or [] if isinstance(r, dict)]
        if many:
            columns = list(dict.fromkeys(k for r in many for k in r if k not in ("image_url", "url")))
            out += ["", say.pick(FIELDS, part), *table([say.pick(FIELDS, c) for c in columns], [[cell(say, r, c) for c in columns] for r in many], [i for i, c in enumerate(columns) if c in LONG])]
    return out


def picks(say: Words, rows: List[Dict[str, Any]]) -> List[str]:
    """The recommended products one below the other, with the reviews that were read and what is still uncertain."""
    out: List[str] = []
    for place, r in enumerate(rows, 1):
        facts = [(say.pick(FIELDS, k), cut(clean(market(say, r[k]) if k == "marketplace" else cell(say, r, k)), 200)) for k in PICK if r.get(k) not in (None, "", []) or k == "price"]
        if r.get("review_count_checked"):
            facts.append((say.pick(FIELDS, "reviews"), say("pick_reviews", checked=r["review_count_checked"], negative=r.get("negative_count", 0), followup=r.get("followup_count", 0), photo=r.get("photo_count", 0))))
        known = [say("seller_reviews") if x == "no_reviews" and r.get("marketplace") == "xianyu" else say.pick(SIGNALS, x) for x in texts(r.get("signals"))]
        facts.append((say.pick(FIELDS, "signals"), clean(("；" if say.lang == "zh" else "; ").join(known))))
        out += [*([""] if out else []), f"{place}. {cut(clean(r.get('title') or ''), 200)}", *pairs(facts), *(f"  “{clean(q)}”" for q in texts(r.get("examples")))]
    return out


def batch_text(say: Words, lines: List[Dict[str, Any]], lookups: Optional[List[Dict[str, Any]]] = None) -> List[str]:
    """One line per lookup. For products, the facts people compare are in the line."""
    def note(x: Dict[str, Any]) -> str:
        if isinstance(x.get("error"), dict):
            code = x["error"].get("code")
            return say.pick(REASONS, code) if code in REASONS and code not in WITH_FACTS else explain(say, code, x["error"].get("message"))
        got = mapping(x.get("result"))
        if rows_of(got)[0] or not got:
            return ""
        return clean(" · ".join(t for t in (cell(say, got, "price"), value(say, got.get("title") or got.get("name")), value(say, got.get("shop_name"))) if t))

    def what(x: Dict[str, Any]) -> str:
        if not x.get("action") and lookups and x.get("index", 0) < len(lookups):      # refused at once, so Fonsuma only gives the reason
            return describe(lookups[x["index"]], 200)
        return " ".join(filter(None, [x.get("action"), ",".join(x.get("marketplaces") or []), clean(x.get("target") or "")]))
    rows = [[str(x.get("index", 0) + 1), x.get("lookup_id") or "", what(x),
             say("line_later") if nothing_yet(x) else say.pick(STATES, x.get("status")), number(x.get("credits", 0)), number(x.get("count", 0)), note(x)] for x in lines]
    return table([say(h) for h in ("h_line", "h_number", "h_what", "h_state", "h_credits", "h_results", "h_note")], rows, (2, 6), (5,))


def checked(data: Dict[str, Any]) -> Any:
    """When the marketplaces were looked at."""
    return data.get("fetched_at") or next((r["fetched_at"] for r in rows_of(data)[1] if r.get("fetched_at")), None)


def without_tokens(value: Any) -> Any:
    """A page token is about a thousand characters long, once for every marketplace. It would bury the results, and
    ``--after`` does not need it."""
    if isinstance(value, list):
        return [without_tokens(x) for x in value]
    if not isinstance(value, dict):
        return value
    long = isinstance(value.get("next_page"), str) and len(value["next_page"]) > 64
    return {**{k: without_tokens(v) for k, v in value.items() if not (long and k == "next_page")}, **({"more": True} if long else {})}


# ---------- notes ----------
def _parts(data: Dict[str, Any]) -> List[Dict[str, Any]]:
    """What belongs to one marketplace: an entry of marketplaces, or the result itself."""
    several = data.get("marketplaces")
    if isinstance(several, list):
        return [p for p in several if isinstance(p, dict)]
    return [{**{k: data[k] for k in ("incomplete", "missing_fields", "missing_counts", "checks", "from_second_source", "next_page") if data.get(k) is not None}, "name": data.get("marketplace")}]


def gone(data: Dict[str, Any]) -> bool:
    """A result whose record was deleted still has its number, and what a batch cost, but no content. An empty result is
    something else: it says where nothing was found and that this cost nothing."""
    lines = [x for x in listing(data.get("lookups")) if x.get("status") == "ok"]
    return set(data) == {"lookup_id"} or "batch_id" in data and bool(lines) and not any("result" in x for x in lines)


def further(data: Dict[str, Any]) -> bool:
    """There are pages behind the ones that were read. They can bring something even if these brought nothing new."""
    return any(p.get("next_page") is not None for p in _parts(data))


def incomplete(data: Dict[str, Any]) -> bool:
    """Something that was asked for did not come. Missing fields alone do not count, a marketplace often has none."""
    return any(isinstance(p.get("incomplete"), dict) or p.get("status") in ("failed", "unavailable") for p in _parts(data))


def notes(say: Words, data: Dict[str, Any], remote: str = "") -> List[Dict[str, Any]]:
    """What a reader has to know before using the numbers. Each note has a code for programs and a sentence for people."""
    out: List[Dict[str, Any]] = []

    def add(code: str, words: str, facts: Dict[str, Any], **filled: Any) -> None:
        out.append({"code": code, **facts, "text": say(words, **filled)})

    _, rows = rows_of(data)
    rows = rows or ([data] if data.get("price_type") else [])
    for part in _parts(data):
        name = part.get("name") or data.get("marketplace")
        where, own = market(say, name), {"marketplace": name}
        kinds = Counter(r["price_type"] for r in rows if isinstance(r.get("price_type"), str) and r.get("marketplace", name) == name)
        if kinds:
            add("price_type", "n_price_types", {**own, "types": dict(kinds)}, where=where, list=say.join(say("n_price_count", type=say.pick(PRICES, k), count=n) for k, n in kinds.most_common()))
        state = part.get("status")
        if state in ("failed", "unavailable", "running"):
            add({"failed": "no_answer"}.get(state, state), {"failed": "n_no_answer", "unavailable": "n_unavailable", "running": "n_running"}[state], own, where=where)
        elif state == "ok" and not part.get("count") and part.get("next_page") is None:
            add("nothing_found", "n_nothing", own, where=where)
        gap = part.get("incomplete")
        if isinstance(gap, dict):
            add("incomplete", "n_incomplete", {**own, **gap}, where=where, requested=gap.get("requested"), delivered=gap.get("delivered"), why=say.pick(REASONS, gap.get("reason")))
        lacking = part.get("missing_fields")
        if isinstance(lacking, list) and lacking:
            counts = mapping(part.get("missing_counts"))
            add("missing_fields", "n_missing", {**own, "fields": lacking, **({"counts": counts} if counts else {})}, where=where,
                fields=say.join(say("n_field_count", field=field_name(say, f), count=counts[f]) if f in counts else field_name(say, f) for f in lacking))
        seen = mapping(part.get("checks"))
        if seen.get("sort") in ("not_applied", "not_verifiable"):
            add(f"sort_{seen['sort']}", f"n_sort_{seen['sort']}", own, where=where)
        wrong = seen.get("filter_mismatches") or 0
        if seen.get("filter") in ("not_applied", "not_verifiable"):
            add(f"filter_{seen['filter']}", f"n_filter_{seen['filter']}", {**own, "mismatches": wrong}, where=where, count=wrong)
        elif wrong:
            add("filter_mismatches", "n_filter_mismatches", {**own, "mismatches": wrong}, where=where, count=wrong)
        if part.get("from_second_source"):
            add("second_source", "n_second_source", {**own, "count": part["from_second_source"]}, where=where, count=part["from_second_source"])
        if part.get("next_page") is not None:
            add("more", "n_more", {**own, "after": remote or data.get("lookup_id")}, where=where, remote=remote or data.get("lookup_id"))
    automatic = sum(1 for r in rows if r.get("auto_review") is True)
    if automatic:
        add("automatic_reviews", "n_auto_reviews", {"count": automatic}, count=automatic)
    if type(data.get("sampled_count")) is int:
        add("sample", "n_sample", {"sampled": data["sampled_count"], "matched": data.get("matched_count")}, sampled=data["sampled_count"], matched=data.get("matched_count"))
    if any(r.get("delivery_scope") == "default" for r in rows or [data]):
        add("default_region", "n_region", {})
    return out


def plan_notes(say: Words, data: Dict[str, Any], remote: str, details: Optional[str]) -> List[Dict[str, Any]]:
    """What a shopping plan leaves open, and the notes of its search. Where products are recommended, only gaps in the
    search matter. What kind of prices the other hundred results have is said when those are read."""
    out: List[Dict[str, Any]] = []

    def add(code: str, words: str, facts: Dict[str, Any], **filled: Any) -> None:
        out.append({"code": code, **facts, "text": say(words, **filled)})

    deep, stopped = data.get("mode") == "deep", False
    for name in texts(data.get("unavailable")):
        add("paused", "n_paused", {"marketplace": name}, where=market(say, name))
    for issue in dict.fromkeys(texts(data.get("issues"))):
        name, _, what = issue.partition(":")
        if what in ("product", "reviews"):
            add("no_details", "n_no_details", {"marketplace": name, "lookup": what}, where=market(say, name), what=say(f"what_{what}"))
        elif what != "search":
            stopped = True
            if issue in ("plan_expired", "plan_changed"):
                add("plan_ended", "n_plan_ended" if issue == "plan_expired" else "n_plan_repriced", {"reason": issue})
            else:
                add("not_compared", "n_not_compared", {"reason": issue}, why=say.pick(ERRORS, issue))
    if deep and data.get("status") == "ended":      # put together here, from the parts
        add("plan_ended", "n_plan_cut" if details else "n_plan_cut_early", {"reason": "not_found"}, remote=details)
    elif deep and not stopped and data.get("recommendations") == [] and results(data["search"]):
        add("no_recommendation", "n_no_recommendation", {})
    own, chosen = notes(say, data["search"], remote), bool(data.get("recommendations"))
    out += [n for n in own if (n["code"] in ("no_answer", "nothing_found", "incomplete", "unavailable") if chosen else n["code"] != "more")]
    further = [n["marketplace"] for n in own if n["code"] == "more"]
    if further and not chosen:
        add("more", "n_more_there", {"marketplaces": further, "after": remote}, names=markets(say, further), remote=remote)
    return out


def nothing_yet(line: Dict[str, Any]) -> bool:
    """A line of a batch that brought nothing so far, although there is more behind it: its pages only repeated what was
    given before, or none of their reviews was for the requested variant."""
    return line.get("status") == "empty" and further(mapping(line.get("result")))


def batch_notes(say: Words, data: Dict[str, Any], remote: str) -> List[Dict[str, Any]]:
    """The same for a batch, by line. Lines are numbered from 1, as in the file that Fonsuma exports."""
    lines, out = data.get("lookups") or [], []

    def add(code: str, words: str, who: List[int], **filled: Any) -> None:
        shown = say.join(f"#{n}" for n in who[:12]) + (" …" if len(who) > 12 else "")
        out.append({"code": code, "lines": who, **{k: v for k, v in filled.items() if k in ("reason",)}, "text": say(words, count=len(who), lines=shown, **filled)})

    failed: Dict[str, List[int]] = {}
    for x in lines:
        if x.get("status") == "failed" and isinstance(x.get("error"), dict):
            failed.setdefault(str(x["error"].get("code")), []).append(x["index"] + 1)
    for code, who in failed.items():
        add("not_charged", "n_lines_failed", who, reason=code, why=say.pick(REASONS, code) if code in REASONS else explain(say, code).rstrip("。."))
    empty = [x["index"] + 1 for x in lines if x.get("status") == "empty" and not nothing_yet(x)]
    if empty:
        add("nothing_found", "n_lines_empty", empty)
    cut = [x["index"] + 1 for x in lines if nothing_yet(x) and incomplete(x["result"])]
    if cut:
        add("incomplete", "n_lines_later", cut)
    later = [x["index"] + 1 for x in lines if nothing_yet(x) and not incomplete(x["result"])]
    if later:      # Fonsuma does not count these as missing, so "missing" would not go on with them
        add("more", "n_lines_more", later)
    again = [x["index"] + 1 for x in lines if x.get("duplicate_of") is not None]
    if again:
        add("repeated", "n_lines_repeated", again)
    own = [x for x in lines if isinstance(x.get("result"), dict) and x.get("duplicate_of") is None]
    short = [x["index"] + 1 for x in own if incomplete(x["result"]) and not nothing_yet(x)]
    if short:
        add("incomplete", "n_lines_incomplete", short, remote=remote)
    kinds: Dict[Any, Counter] = {}
    lacking: Counter = Counter()
    for x in own:
        rows = rows_of(x["result"])[1] or [x["result"]]
        for r in rows:
            if isinstance(r.get("price_type"), str):
                kinds.setdefault(r.get("marketplace") or x["result"].get("marketplace"), Counter())[r["price_type"]] += 1
        for part in _parts(x["result"]):
            for f in part.get("missing_fields") or []:
                counts = mapping(part.get("missing_counts"))
                lacking[f] += counts.get(f, 1)
    for name, count in kinds.items():
        out.append({"code": "price_type", "marketplace": name, "types": dict(count),
                    "text": say("n_price_types", where=market(say, name), list=say.join(say("n_price_count", type=say.pick(PRICES, k), count=n) for k, n in count.most_common()))})
    if lacking:
        out.append({"code": "missing_fields", "counts": dict(lacking), "text": say("n_missing_lines", fields=say.join(say("n_field_count", field=field_name(say, f), count=n) for f, n in lacking.most_common()))})
    total = sum(x.get("credits") or 0 for x in lines)
    if type(data.get("credits_used")) is int and total != data["credits_used"]:
        out.append({"code": "sum", "lines_total": total, "credits_used": data["credits_used"], "text": say("n_sum", lines=number(total), total=number(data["credits_used"]), remote=remote)})
    return out
