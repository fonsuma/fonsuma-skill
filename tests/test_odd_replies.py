"""Replies that are damaged, or come from a newer Fonsuma, end in an answer and never in a crash or a second purchase."""
from __future__ import annotations

import contextlib
import copy
import io
import json
import os
import random
from unittest.mock import patch

from base import ALPHA, Case
from fonsuma import cli, client

JUNK = [None, True, False, -1, 0, 10 ** 30, 1.5, "", "text", "9" * 25, [], ["x"], [None], {}, {"a": 1}, [{"index": "x"}]]


def damage(value, rng):
    """Replace or remove one thing, somewhere in the reply."""
    value = copy.deepcopy(value)
    at, spots = [value], []
    while at:
        here = at.pop()
        for key in list(here) if isinstance(here, dict) else range(len(here)):
            spots.append((here, key))
            if isinstance(here[key], (dict, list)):
                at.append(here[key])
    if not spots:
        return rng.choice(JUNK)
    here, key = rng.choice(spots)
    if isinstance(here, dict) and rng.random() < 0.3:
        del here[key]
    else:
        here[key] = rng.choice(JUNK)
    return value


class Odd(Case):
    def run_here(self, *args):
        """In this process, because it is done hundreds of times."""
        out, err = io.StringIO(), io.StringIO()
        with patch.dict(os.environ, self.env(ALPHA), clear=True), patch.object(client, "pause", lambda _: None), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main([*args])
        self.seen += [out.getvalue(), err.getvalue()]
        return code, out.getvalue(), err.getvalue()

    def test_damaged_replies_never_crash_the_command(self):
        rng = random.Random(20261231)
        path = self.file("list.jsonl", "".join(json.dumps(x) + "\n" for x in (
            {"action": "product", "marketplace": "jd", "id": "100012043978"}, {"action": "product", "marketplace": "jd", "id": "100012043978"},
            {"action": "search", "marketplaces": ["jd", "pinduoduo"], "keyword": "Tarnfell mixed"}, {"action": "product", "marketplace": "jd", "id": "100000000404"})))
        plain = self.stub.answer
        bought = json.loads(self.run_here("run", "search", "Tarnfell partial", "--marketplaces", "jd", "--limit", "30", "--yes", "--max-credits", "90", "--json")[1])["lookup_id"]
        batch = json.loads(self.run_here("batch", path, "--yes", "--max-credits", "90", "--json")[1])["batch_id"]
        plan = json.loads(self.run_here("shop", "Tarnfell", "--mode", "deep", "--yes", "--max-credits", "500", "--json")[1])["order"]
        chosen = {"path": "", "seen": 0}

        def answer(method, path, query, head, body):
            status, data, more = plain(method, path, query, head, body)
            if isinstance(data, dict) and chosen["path"] in f"{method} {path}":
                data = damage(data, rng)
            return status, data, more
        self.stub.answer = answer
        commands = [
            (("run", "search", "Tarnfell", "--marketplaces", "jd,douyin", "--yes", "--max-credits", "90"), ["POST /v1/quote", "POST /v1/search", "GET /v1/lookups", "GET /v1/credits"]),
            (("batch", path, "--yes", "--max-credits", "90"), ["POST /v1/quote", "POST /v1/batches", "GET /v1/batches", "GET /v1/credits"]),
            (("get", bought), ["GET /v1/lookups"]), (("get", batch), ["GET /v1/batches"]), (("status", bought), ["GET /v1/lookups"]), (("status", batch), ["GET /v1/batches"]),
            (("missing", batch), ["/missing"]), (("missing", bought, "--run", "--yes", "--max-credits", "90"), ["/missing", "POST /v1/quote", "GET /v1/batches"]),
            (("find", "a-number-from-elsewhere"), ["GET /v1/requests"]), (("cancel", batch), ["/v1/batches"]), (("credits",), ["GET /v1/credits"]), (("status",), ["GET /v1/status"]),
            (("capabilities",), ["GET /v1/capabilities"]), (("check", "https://item.jd.com/1.html"), ["POST /v1/check"]), (("quote", "--file", path), ["POST /v1/quote"]),
            (("run", "product", "--marketplace", "jd", "--id", "100012043977", "--yes", "--max-credits", "90"), ["GET /v1/lookups"]),
            (("shop", "Tarnfell mixed", "--mode", "quick", "--yes", "--max-credits", "90"), ["POST /v1/shopping"]), (("shop", "Tarnfell", "--mode", "deep", "--yes", "--max-credits", "500"), ["POST /v1/shopping"]),
            (("shop", "Tarnfell", "--mode", "deep", "--quote-only"), ["POST /v1/shopping"]), (("resume", plan), ["POST /v1/shopping"]), (("status", plan), ["GET /v1/lookups", "GET /v1/batches"]), (("find", plan), ["GET /v1/lookups", "GET /v1/batches"]),
        ]
        codes = set()
        for turn in range(880):
            args, places = commands[turn % len(commands)]
            chosen["path"] = rng.choice(places)
            before, self.stub.credits["alpha"] = len(self.stub.orders), 5000
            code, out, err = self.run_here(*args, *rng.choice([(), ("--json",), ("--lang", "zh"), ("--json", "--lang", "zh")]))
            with self.subTest(turn=turn, args=args, damaged=chosen["path"], out=out[-300:], err=err[-300:]):
                self.assertNotEqual(code, 1, "the program crashed")
                self.assertFalse(code in (2, 3, 4, 5, 9) and self.stub.credits["alpha"] < 5000, "charged, and yet this ending says that nothing was")
                self.assertLessEqual(len(self.stub.orders) - before, 2 if args[0] == "shop" else 1)      # a plan has a search and, in deep mode, one list of details
            codes.add(code)
        self.assertGreaterEqual(codes, {0, 6, 8, 9})      # the damage did have consequences

    def test_a_paid_result_is_shown_even_if_its_form_is_unknown(self):
        """The table cannot be drawn. The data was paid for, so it has to come out all the same."""
        path = self.file("ids.csv", "marketplace,id\njd,100000000001\njd,100000000011\n")
        real = self.stub.see
        self.stub.see = lambda *a: {**real(*a), "lookups": [{**x, "marketplaces": 5, "credits": "ten"} for x in real(*a)["lookups"]]}
        done = self.cli("batch", path, "--action", "product", "--yes", "--max-credits", "20")
        self.assertEqual((done.code, done.state, [n["code"] for n in done.data["notes"]], len(done.data["result"]["lookups"])), (6, "incomplete", ["not_checked"], 2))
        shown = self.text("get", done.data["batch_id"])
        self.assertEqual(shown.code, 6)
        self.assertIn('"title": "Tarnfell 徒步保温杯 750ml"', shown.out)

    def test_a_newer_fonsuma_with_more_fields_and_words(self):
        """New fields, notes, states and marketplaces are passed on to programs and do not disturb the text for people."""
        plain = self.stub.answer

        def answer(method, path, query, head, body):
            status, data, more = plain(method, path, query, head, body)
            if "items" in data:
                data = {**data, "new_thing": {"a": [1, 2]}}
                data["marketplaces"] = [{**m, "checks": {"sort": "guessed"}, "incomplete": {"requested": 9, "delivered": 5, "reason": "solar_storm"}} for m in data["marketplaces"]]
                data["items"] = [{**x, "price_type": "auction", "aura": "blue"} for x in data["items"]]
            return status, data, more
        self.stub.answer = answer
        done = self.cli("run", "search", "Tarnfell", "--marketplaces", "jd", "--yes", "--max-credits", "20")
        self.assertEqual((done.code, done.data["result"]["new_thing"], done.data["result"]["items"][0]["aura"]), (6, {"a": [1, 2]}, "blue"))
        shown = self.text("get", done.data["lookup_id"])
        self.assertIn("5 of 9 were delivered, because solar_storm", shown.out)
        self.assertIn("auction price for 10", shown.out)
