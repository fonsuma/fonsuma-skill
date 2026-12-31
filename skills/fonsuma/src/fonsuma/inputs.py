"""Turns options and files into lookups, exactly as the API names them.

An option that a lookup does not have, or a misspelled column, is an error here. Passed on, it could be ignored, and the
customer would pay for something other than what they asked for. What a value may be is left to Fonsuma, which checks
everything for free when it quotes.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass, field
import hashlib
import io
import json
from pathlib import Path
import re
import sys
from typing import Any, Dict, List, Optional, Tuple

from .client import read_json

SPEC = json.loads(Path(__file__).with_name("spec.json").read_text(encoding="utf-8"))
ACTIONS: Dict[str, Dict[str, Any]] = SPEC["actions"]
MARKETPLACES = [m["name"] for m in SPEC["marketplaces"]]
MODES, INTENTS = list(SPEC["shopping"]["modes"]), list(SPEC["shopping"]["intents"])
OPTIONS = ("marketplaces", "marketplace", "id", "limit", "page", "sort", "filter", "same_sku", "min_price", "max_price")
MOST_LINES = 100
MOST_BYTES = 5 * 1024 * 1024


class BadInput(Exception):
    """The first argument names a message in words.py, the rest fills it in."""

    def __init__(self, what: str, /, **facts: Any) -> None:
        super().__init__(what)
        self.what, self.facts = what, facts


@dataclass
class Request:
    kind: str                                   # lookup, batch or plan
    path: str                                   # the last part of the address
    body: Dict[str, Any]                        # what is sent, before the quote number and the limit are added
    label: str
    lookups: List[Dict[str, Any]]
    doubts: List[Tuple[int, str]] = field(default_factory=list)      # line, product number that looks rounded

    @property
    def quote(self) -> Dict[str, Any]:
        return {"lookups": self.lookups} if self.kind == "batch" else dict(self.lookups[0])

    @property
    def mark(self) -> str:
        """The same request gets the same fingerprint, whatever order its marketplaces or lines were written in."""
        def plain(one: Dict[str, Any]) -> str:
            one = dict(one)
            if isinstance(one.get("marketplaces"), list):
                one["marketplaces"] = sorted(set(map(str, one["marketplaces"])))
            if isinstance(one.get("keyword"), str):
                one["keyword"] = " ".join(one["keyword"].split())
            return json.dumps(one, sort_keys=True, ensure_ascii=False)
        return hashlib.sha256("\n".join([self.kind, *sorted(map(plain, self.lookups))]).encode()).hexdigest()


def marketplaces(value: Any) -> List[str]:
    names = [str(v).strip() for v in value] if isinstance(value, list) else re.split(r"[\s,;|，、；]+", str(value).strip())
    names = list(dict.fromkeys(n.lower() for n in names if n))
    for name in names:
        if name not in MARKETPLACES:
            raise BadInput("bad_marketplace", name=name[:40], names=", ".join(MARKETPLACES))
    return names


def lookup(action: Any, given: Dict[str, Any]) -> Dict[str, Any]:
    """One lookup as the API takes it. Empty values are left out, unknown ones are refused."""
    if action not in ACTIONS:
        raise BadInput("bad_action", name=str(action)[:40], names=", ".join(ACTIONS))
    params, out = ACTIONS[action]["params"], {"action": action}
    for name, value in given.items():
        if value is None or value == "" or (value is False and name == "same_sku"):
            continue
        if name not in params:
            raise BadInput("not_an_option", name=name[:40], action=action, names=", ".join(params))
        out[name] = marketplaces(value) if name == "marketplaces" else marketplaces(value)[0] if name == "marketplace" else value
    if "marketplaces" in params and not out.get("marketplaces"):
        raise BadInput("needs_marketplaces", action=action, names=", ".join(ACTIONS[action]["marketplaces"]))
    target = ACTIONS[action]["target"]
    if target and not out.get(target) and not (out.get("id") and out.get("marketplace")):
        raise BadInput(f"needs_{target}", action=action)
    if target == "url" and out.get("url") and (out.get("id") or out.get("marketplace")):
        raise BadInput("url_or_id")
    return out


def describe(one: Dict[str, Any], most: int = 80) -> str:
    """A short line for people: search jd, taobao: Tarnfell (limit 40). The options are part of what is approved."""
    where = one.get("marketplaces") or ([one["marketplace"]] if one.get("marketplace") else [])
    what = one.get("keyword") or one.get("url") or one.get("image_url") or one.get("id") or ""
    line = " ".join([one["action"], ", ".join(map(str, where))]).strip() + (f": {what}" if what else "")
    more = [f"{k.replace('_', '-')} {one[k]}" for k in ("mode", "intent", "limit", "sort", "filter", "min_price", "max_price") if one.get(k) is not None]
    more += ["same-sku"] * bool(one.get("same_sku")) + ["next page"] * (one.get("page") is not None)
    line, end = line if len(line) <= most else line[:most - 1] + "…", f" ({', '.join(more)})" if more else ""
    return line + end


def single(action: str, target: Optional[str], options: Dict[str, Any]) -> Request:
    given, name = dict(options), ACTIONS.get(action, {}).get("target")
    if target is not None:
        if action in ACTIONS and not name:
            raise BadInput("no_target", action=action)
        if action == "shop" and not re.search(r"[./]", target):      # the products of one shop, and not the command of the same name
            raise BadInput("shop_needs_link")
        given[name or "url"] = target.strip()
    one = lookup(action, given)
    return Request("lookup", action, {k: v for k, v in one.items() if k != "action"}, describe(one), [one])


def shopping(words: str, mode: str, intent: Optional[str], where: Optional[str]) -> Request:
    """A shopping request. Which marketplaces suit it is left to Fonsuma, so that this command, MCP and the console agree."""
    keyword, names = words.strip(), None if where is None else marketplaces(where)
    if not keyword:
        raise BadInput("needs_keyword", action="shop")
    if re.search(r"https?:|www\.|\w\.(?:com|cn)\b", keyword, re.I):      # likely somebody who wants the products of one shop
        raise BadInput("shop_takes_words")
    if names == []:      # an empty variable in a script must not turn "only there" into "everywhere"
        raise BadInput("no_names", names=", ".join(MARKETPLACES))
    body = {"mode": mode, "keyword": keyword, **({"intent": intent} if intent else {}), **({"marketplaces": names} if names else {})}
    return Request("plan", "shopping", body, describe({"action": "shop", **body}), [body])


def several(lookups: List[Dict[str, Any]], doubts: Optional[List[Tuple[int, str]]] = None) -> Request:
    label = f"{len(lookups)} × " if len(lookups) > 1 else ""
    return Request("batch", "batches", {"lookups": lookups}, label + describe(lookups[0], 60), lookups, doubts or [])


# ---------- files ----------
_SPREADSHEET = re.compile(r"\d+(\.\d+)?[eE][+-]?\d+")


def _text_of(value: str) -> str:
    """Undo what an export or a spreadsheet does to keep a number as text: '123, ="123", a leading tab."""
    value = value.strip()
    quoted = re.fullmatch(r'="(.*)"', value)
    return quoted[1] if quoted else value[1:] if value.startswith("'") else value


def _number(value: str) -> str:
    """A product number with every digit. Spreadsheets shorten long ones, and the shortened one is another product."""
    if _SPREADSHEET.fullmatch(value) and not re.fullmatch(r"[0-9a-f]{24}", value):
        raise BadInput("shortened_id", value=value[:40])
    return value


def _typed(name: str, value: Any, kind: str) -> Any:
    """Cells are text. The API wants numbers and true or false."""
    if isinstance(value, str) and kind in ("integer", "number", "boolean"):
        text = value.strip()
        if kind == "boolean" and text.lower() in ("true", "yes", "1", "false", "no", "0", ""):
            return text.lower() in ("true", "yes", "1")
        try:
            return int(text) if kind == "integer" or re.fullmatch(r"[+-]?\d+", text) else float(text)
        except ValueError:
            raise BadInput("bad_value", name=name, value=text[:40]) from None
    if name == "id":
        if isinstance(value, float) or isinstance(value, bool):
            raise BadInput("shortened_id", value=str(value)[:40])
        return _number(str(value).strip())
    return value


def _decode(raw: bytes) -> str:
    """UTF-8, or the encoding that Excel uses for CSV files in China."""
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise BadInput("bad_encoding")


def _csv_rows(text: str) -> List[Tuple[int, Dict[str, Any]]]:
    csv.field_size_limit(2 ** 31 - 1)
    head_line = text.lstrip("\n").split("\n", 1)[0]
    mark = next((m for m in (",", "\t", ";") if m in head_line), ",")
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=mark)
    rows = [(reader.line_num, [_text_of(c) for c in row]) for row in reader if any(c.strip() for c in row)]
    if not rows:
        raise BadInput("empty_file")
    head = [c.strip().lower().replace("-", "_").replace(" ", "_") for c in rows[0][1]]
    known = {"action", *(p for a in ACTIONS.values() for p in a["params"])}
    odd = [c for c in head if c not in known]
    if odd or len(set(head)) != len(head):
        raise BadInput("bad_columns", odd=", ".join(odd[:8]) or ", ".join(head), names=", ".join(sorted(known)))
    out = []
    for number, cells in rows[1:]:
        if len(cells) > len(head) and any(cells[len(head):]):
            raise BadInput("bad_row", line=number)
        out.append((number, dict(zip(head, cells))))
    return out


def _json_rows(text: str) -> List[Tuple[int, Dict[str, Any]]]:
    out = []
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = read_json(line)
        except ValueError:
            raise BadInput("bad_json", line=number) from None
        if not isinstance(row, dict):
            raise BadInput("bad_json", line=number)
        out.append((number, row))
    return out


def from_file(name: str, kind: Optional[str], action: Optional[str], shared: Dict[str, Any]) -> Request:
    """Read a list of lookups. ``action`` and ``shared`` fill in what a line does not say itself."""
    try:
        raw = sys.stdin.buffer.read(MOST_BYTES + 1) if name == "-" else Path(name).expanduser().open("rb").read(MOST_BYTES + 1)
    except OSError as error:
        raise BadInput("no_file", name=name, why=error.strerror or type(error).__name__) from None
    if len(raw) > MOST_BYTES:
        raise BadInput("big_file")
    kind = kind or {".csv": "csv", ".tsv": "csv", ".jsonl": "jsonl", ".ndjson": "jsonl"}.get(Path(name).suffix.lower(), "text")
    text = _decode(raw)
    if kind == "text":
        if action not in ACTIONS:
            raise BadInput("text_needs_action", names=", ".join(a for a, v in ACTIONS.items() if v["target"]))
        target = ACTIONS[action]["target"]
        if not target:
            raise BadInput("no_target", action=action)
        rows = [(n, {target: line.strip()}) for n, line in enumerate(text.splitlines(), 1) if line.strip() and not line.lstrip().startswith("#")]
    else:
        rows = _csv_rows(text) if kind == "csv" else _json_rows(text)
    if not rows:
        raise BadInput("empty_file")
    if len(rows) > MOST_LINES:
        raise BadInput("too_many", count=len(rows), most=MOST_LINES)
    lookups, doubts = [], []
    for number, row in rows:
        try:
            chosen = row.pop("action", None) or action
            if chosen not in ACTIONS:
                raise BadInput("bad_action" if chosen else "needs_action", name=str(chosen)[:40], names=", ".join(ACTIONS))
            params = ACTIONS[chosen]["params"]
            own = {k: _typed(k, v, params.get(k, "")) for k, v in row.items() if v is not None and v != ""}
            # A shared option only applies to the lookups that have it. One that fits no line at all is refused below.
            one = lookup(chosen, {**{k: v for k, v in shared.items() if k in params}, **own})
        except BadInput as error:
            raise BadInput("bad_line", line=number, inner=error) from None
        lookups.append(one)
        if isinstance(one.get("id"), str) and re.fullmatch(r"\d{15}0{2,}", one["id"]):
            doubts.append((number, one["id"]))      # fifteen digits and then only zeros is what a spreadsheet leaves behind
    for name, value in shared.items():
        if value not in (None, False) and not any(name in ACTIONS[one["action"]]["params"] for one in lookups):
            raise BadInput("unused_option", name=name.replace("_", "-"))
    return several(lookups, doubts)
