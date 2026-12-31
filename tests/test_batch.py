"""Lists: reading files, repeated and wrong lines, sums, partial results, buying only what is missing."""
from __future__ import annotations

import json
import re

from base import ALPHA, Case

YES = ("--yes", "--max-credits", "500")


def line(**one) -> str:
    return json.dumps(one, ensure_ascii=False) + "\n"


class Batches(Case):
    def test_repeated_lines_are_paid_once_and_the_lines_add_up(self):
        """The same product as a link, as a link with tracking, and as a number."""
        path = self.file("list.jsonl", line(action="product", url="https://item.jd.com/100012043978.html") + line(action="product", url="https://item.jd.com/100012043978.html?utm=x")
                         + line(action="product", marketplace="jd", id="100012043978") + line(action="search", marketplaces=["jd", "douyin"], keyword="Tarnfell"))
        quoted = self.cli("quote", "--file", path)
        self.assertEqual((quoted.code, quoted.data["credits"]["quoted"], [x["credits"] for x in quoted.data["result"]["lookups"]]), (0, 62, [10, 0, 0, 52]))
        done = self.cli("batch", path, "--yes", "--max-credits", "62")
        lines = done.data["result"]["lookups"]
        self.assertEqual((done.code, done.state), (0, "finished"))
        self.assertEqual(([x["credits"] for x in lines], done.data["result"]["credits_used"], done.data["credits"]["used"]), ([10, 0, 0, 52], 62, 62))
        self.assertEqual([x.get("duplicate_of") for x in lines], [None, 0, 0, None])
        self.assertEqual({x["result"]["id"] for x in lines[:3]}, {"100012043978"})      # each line still has its result
        self.assertEqual((self.stub.credits["alpha"], done.data["credits"]["left"]), (4938, 4938))
        self.assertEqual([n["lines"] for n in done.data["notes"] if n["code"] == "repeated"], [[2, 3]])
        (_, body), = self.posts("/v1/batches")
        self.assertEqual((body["max_credits"], len(body["lookups"]), body["quote_id"] in self.stub.quotes), (62, 4, True))

    def test_a_line_that_brought_nothing_new_yet(self):
        """Its pages only repeated earlier reviews. That is free, there is more behind them, and "missing" goes on from there."""
        path = self.file("ids.csv", "action,marketplace,id\nreviews,taobao,100000000055\nreviews,taobao,100000000001\n")
        done = self.cli("batch", path, "--yes", "--max-credits", "44")
        batch, lines = done.data["batch_id"], done.data["result"]["lookups"]
        self.assertEqual((done.code, done.state, done.data["credits"]["used"], [(x["status"], x["credits"]) for x in lines]), (6, "incomplete", 22, [("empty", 0), ("ok", 22)]))
        self.assertEqual(([(n["code"], n["lines"]) for n in done.data["notes"] if "lines" in n], done.data["next"]), ([("incomplete", [1])], [f"fonsuma missing {batch}"]))
        shown = self.text("get", batch).out
        self.assertIn("nothing yet, more behind", shown)
        self.assertNotIn("othing found", shown)
        rest = self.cli("missing", batch).data["result"]["lookups"]
        self.assertEqual([(x["id"], x["limit"], x["page"]) for x in rest], [("100000000055", 20, "next:3:0123456789abcdef")])
        more = self.cli("missing", batch, "--run", "--yes", "--max-credits", "22")
        self.assertEqual((more.code, len(more.data["result"]["lookups"][0]["result"]["reviews"]), self.posts("/v1/batches")[1][1]["lookups"][0]["page"]), (0, 20, "next:3:0123456789abcdef"))
        alone = self.cli("batch", self.file("one.csv", "action,marketplace,id\nreviews,taobao,100000000055\n"), "--yes", "--max-credits", "22")
        self.assertEqual((alone.code, alone.state, alone.data["credits"]["used"]), (6, "incomplete", 0))      # not "nothing found", which would end the search

    def test_a_line_without_a_review_of_this_variant_yet(self):
        """Fonsuma does not call that incomplete, so "missing" has nothing to offer. It goes on with --after."""
        done = self.cli("batch", self.file("ids.jsonl", line(action="reviews", marketplace="jd", id="100000000066", same_sku=True)), "--yes", "--max-credits", "64")
        self.assertEqual((done.code, done.state, done.data["credits"]["used"], [(n["code"], n["lines"]) for n in done.data["notes"] if "lines" in n], done.data.get("next")), (6, "incomplete", 0, [("more", [1])], None))
        lookup = done.data["result"]["lookups"][0]["lookup_id"]
        more = self.cli("run", "reviews", "--marketplace", "jd", "--id", "100000000066", "--same-sku", "--after", lookup, "--yes", "--max-credits", "64")
        self.assertEqual((more.code, self.posts("/v1/reviews")[0][1]["page"]), (0, "jd-page-2"))
        alone = self.cli("run", "reviews", "--marketplace", "jd", "--id", "100000000066", "--same-sku", "--yes", "--max-credits", "64")
        self.assertEqual((alone.code, alone.state, alone.data["credits"]["used"], {n["code"] for n in alone.data["notes"]}), (6, "incomplete", 0, {"more", "sample"}))

    def test_a_sum_that_is_wrong_is_reported(self):
        path = self.file("list.jsonl", line(action="product", marketplace="jd", id="100012043978") * 2)
        self.stub.see_real = self.stub.see

        def see(bid, full=False, page=1):
            out = self.stub.see_real(bid, full, page)
            for x in out["lookups"]:
                x["credits"] = 10
            return out
        self.stub.see = see
        done = self.cli("batch", path, *YES)
        self.assertEqual([(n["lines_total"], n["credits_used"]) for n in done.data["notes"] if n["code"] == "sum"], [(20, 10)])

    def test_a_quote_that_does_not_add_up_buys_nothing(self):
        path = self.file("list.jsonl", line(action="product", marketplace="jd", id="1") + line(action="product", marketplace="jd", id="2"))
        real = self.stub.quote
        self.stub.quote = lambda body, head: {**real(body, head), "credits": 11}
        done = self.cli("batch", path, *YES)
        self.assertEqual((done.code, done.state, self.stub.orders), (9, "offline", []))

    def test_more_than_one_page_of_results(self):
        path = self.file("ids.csv", "marketplace,id\n" + "".join(f"jd,{100000000001 + 10 * i}\n" for i in range(60)))
        done = self.cli("batch", path, "--action", "product", "--yes", "--max-credits", "600")
        self.assertEqual((done.code, [x["index"] for x in done.data["result"]["lookups"]]), (0, list(range(60))))
        self.assertEqual(sum(x["credits"] for x in done.data["result"]["lookups"]), 600)
        self.assertEqual([p for _, p, _, _ in self.stub.log if "results=true" in p][-1].split("page=")[1], "3")

    def test_a_page_that_cannot_be_read_is_not_a_result(self):
        path = self.file("ids.csv", "marketplace,id\n" + "".join(f"jd,{100000000001 + 10 * i}\n" for i in range(30)))
        real, cut = self.stub.see, []

        def see(bid, full=False, page=1):
            out = real(bid, full, page)
            if page == 2 and len(cut) < 1:
                cut.append(1)
                out["lookups"] = []
            return out
        self.stub.see = see
        first = self.cli("batch", path, "--action", "product", *YES)
        self.assertEqual((first.code, first.state), (7, "running"))
        again = self.cli("resume")
        self.assertEqual((again.code, len(again.data["result"]["lookups"]), len(self.stub.orders)), (0, 30, 1))

    def test_partial_results_say_what_is_missing_and_price_only_that(self):
        path = self.file("list.jsonl", line(action="search", marketplaces=["jd"], keyword="Tarnfell partial", limit=30) + line(action="search", marketplaces=["jd", "pinduoduo"], keyword="Tarnfell mixed")
                         + line(action="product", marketplace="jd", id="100000000404") + line(action="search", marketplaces=["jd"], keyword="Tarnfell noanswer"))
        done = self.cli("batch", path, *YES)
        self.assertEqual((done.code, done.state, done.data["credits"]["used"]), (6, "incomplete", 40))
        notes = {(n["code"], n.get("reason")): n for n in done.data["notes"]}
        self.assertEqual((notes[("incomplete", None)]["lines"], notes[("not_charged", "not_found")]["lines"], notes[("not_charged", "no_answer")]["lines"]), ([1, 2], [3], [4]))
        batch = done.data["batch_id"]
        self.assertEqual(done.data["next"], [f"fonsuma missing {batch}"])

        gaps = self.cli("missing", batch)      # a link that leads nowhere is not worth buying again
        self.assertEqual((gaps.code, gaps.data["credits"]["quoted"], gaps.data["result"]["reasons"]), (0, 82, ["no_answer"] * 3))
        self.assertEqual([(x.get("limit"), x["marketplaces"]) for x in gaps.data["result"]["lookups"]], [(20, ["jd"]), (None, ["pinduoduo"]), (None, ["jd"])])
        self.assertEqual(len(self.stub.orders), 1)
        self.assertEqual(self.cli("missing", batch, "--run").state, "approval_needed")
        self.cli("missing", batch, "--run", "--yes", "--max-credits", "82")
        self.assertEqual(len(self.stub.orders), 2)
        self.assertEqual(self.posts("/v1/batches")[1][1]["lookups"][0]["page"][:7], "pt1.jdx")

    def test_partial_single_lookup(self):
        done = self.cli("run", "search", "Tarnfell partial", "--marketplaces", "jd", "--limit", "30", *YES)
        self.assertEqual((done.code, done.state, done.data["credits"]["used"]), (6, "incomplete", 20))
        note, = [n for n in done.data["notes"] if n["code"] == "incomplete"]
        self.assertEqual((note["requested"], note["delivered"], note["reason"], note["marketplace"]), (30, 10, "no_answer", "jd"))
        self.assertIn("10 of 30 were delivered, because the marketplace did not respond", note["text"])
        self.assertEqual(self.cli("missing", done.data["lookup_id"]).data["result"]["lookups"][0]["limit"], 20)
        whole = self.cli("run", "search", "Tarnfell", "--marketplaces", "jd", *YES)
        nothing = self.cli("missing", whole.data["lookup_id"])
        self.assertEqual((nothing.code, nothing.data["result"]["lookups"]), (0, []))

    def test_lost_reply_of_a_batch(self):
        path = self.file("links.txt", "https://item.jd.com/100012043978.html\nhttps://item.jd.com/100012043988.html\n")
        self.stub.fault("POST /v1/batches", "drop_reply")
        self.stub.fault("GET /v1/requests", "lose", times=5)
        lost = self.cli("batch", path, "--action", "product", *YES)
        self.assertEqual(lost.code, 8)
        turned = self.file("turned.txt", "https://item.jd.com/100012043988.html\nhttps://item.jd.com/100012043978.html\n")      # the same list in another order
        again = self.cli("batch", turned, "--action", "product", *YES)
        self.assertEqual((again.code, again.data["order"], len(self.stub.orders)), (0, lost.data["order"], 1))

    def test_cancel_stops_what_has_not_started(self):
        self.stub.polls = 10 ** 6
        path = self.file("ids.csv", "marketplace,id\n" + "".join(f"jd,{100000000001 + 10 * i}\n" for i in range(8)))
        started = self.cli("batch", path, "--action", "product", *YES, "--wait", "0")
        self.assertEqual(started.code, 7)
        batch = started.data["batch_id"]
        seen = self.cli("status", batch)
        self.assertEqual((seen.code, seen.data["result"]["total"]), (7, 8))
        stopped = self.cli("cancel", started.data["order"])
        self.assertEqual((stopped.code, stopped.data["batch_id"]), (0, batch))
        end = self.cli("resume")
        self.assertEqual((end.code, end.state), (6, "incomplete"))
        done = [x for x in end.data["result"]["lookups"] if x["status"] == "ok"]
        self.assertTrue(0 < len(done) < 8)
        self.assertEqual((self.stub.credits["alpha"], end.data["credits"]["used"]), (5000 - 10 * len(done), 10 * len(done)))
        self.assertEqual({x["error"]["code"] for x in end.data["result"]["lookups"] if x["status"] == "failed"}, {"cancelled"})
        self.assertEqual(self.cli("cancel", batch).code, 0)      # again does no harm

    def test_wrong_lines_stop_the_batch_unless_they_may_be_skipped(self):
        path = self.file("links.txt", "https://item.jd.com/100012043978.html\nhttps://example.com/nothing\n")
        done = self.cli("batch", path, "--action", "product", *YES)
        self.assertEqual((done.code, done.state, self.stub.orders), (2, "not_understood", []))
        self.assertIn("#2 product: https://example.com/nothing: No product was found in this link.", self.text("quote", "product", "--file", path).out)
        asked = self.cli("batch", path, "--action", "product")
        self.assertTrue(asked.data["next"][0].endswith("--yes --max-credits 10 --skip-invalid"))
        done = self.cli("batch", path, "--action", "product", "--skip-invalid", *YES)
        self.assertEqual((done.code, [x["status"] for x in done.data["result"]["lookups"]], done.data["credits"]["used"]), (6, ["ok", "failed"], 10))
        none = self.file("none.txt", "https://example.com/nothing\n")
        self.assertEqual((self.cli("batch", none, "--action", "product", "--skip-invalid", *YES).code, len(self.stub.orders)), (2, 1))

    def test_a_key_that_may_not_use_a_marketplace(self):
        self.stub.limits[ALPHA] = {"marketplaces": ["jd"]}
        path = self.file("list.jsonl", line(action="product", marketplace="jd", id="100000000001") + line(action="product", marketplace="douyin", id="3712345678901234561"))
        done = self.cli("batch", path, "--skip-invalid", *YES)
        self.assertEqual((done.code, done.data["result"]["lookups"][1]["error"]["code"], done.data["credits"]["used"]), (6, "marketplace_not_allowed", 10))


class Files(Case):
    def sent(self, *args, **how):
        done = self.cli("quote", *args, **how)
        return done, (self.posts("/v1/quote") or [(None, {})])[-1][1].get("lookups")

    def test_every_format_gives_the_same_lookups(self):
        want = [{"action": "product", "marketplace": "douyin", "id": "3712345678901234567"}, {"action": "product", "marketplace": "jd", "id": "100012043978"}]
        for name, content in (
                ("a.jsonl", line(**want[0]) + "\n" + line(**want[1])), ("b.jsonl", '{"action":"product","marketplace":"douyin","id":3712345678901234567}\n' + line(**want[1])),
                ("c.csv", "action,marketplace,id\nproduct,douyin,3712345678901234567\nproduct,jd,100012043978\n"), ("d.csv", "\ufeffaction;marketplace;id\r\nproduct;douyin;'3712345678901234567\r\nproduct;jd;=\"100012043978\"\r\n"),
                ("e.tsv", "Marketplace\tID\ndouyin\t3712345678901234567\njd\t100012043978\n")):
            done, lookups = self.sent("product", "--file", self.file(name, content))
            self.assertEqual((done.code, lookups), (0, want), name)

    def test_text_chinese_encodings_and_standard_input(self):
        for content in ("保温杯\n# a remark\n\n 不锈钢杯 \n".encode(), "保温杯\n不锈钢杯\n".encode("gb18030"), "\ufeff保温杯\r\n不锈钢杯\r\n".encode()):
            done, lookups = self.sent("search", "--file", self.file("words.txt", content), "--marketplaces", "jd|taobao", "--limit", "20")
            self.assertEqual((done.code, [x["keyword"] for x in lookups], lookups[0]["marketplaces"], lookups[0]["limit"]), (0, ["保温杯", "不锈钢杯"], ["jd", "taobao"], 20))
        done, lookups = self.sent("search", "--file", "-", "--marketplaces", "jd", stdin="Tarnfell\n")
        self.assertEqual((done.code, len(lookups)), (0, 1))

    def test_mistakes_are_named_and_nothing_is_sent(self):
        for name, content, args, words in (
                ("a.csv", "marketplace,id\ndouyin,3.71235E+18\n", ("product",), "Line 2: The product number 3.71235E+18 was shortened by a spreadsheet"),
                ("b.jsonl", '{"action":"product","marketplace":"douyin","id":3.71235e18}\n', (), "Line 1: The product number"),
                ("c.csv", "marketplaces,keyword,limitt\njd,Tarnfell,20\n", ("search",), "Not recognized: limitt"),
                ("d.jsonl", line(action="search", marketplaces=["jd"], keyword="x", budget=5), (), "search has no option called budget"),
                ("e.jsonl", "{broken\n", (), "Line 1 is not a JSON object"),
                ("f.csv", "marketplaces,keyword,limit\njd,Tarnfell,many\n", ("search",), "limit has a value that is not valid: many"),
                ("g.txt", "x\n" * 101, ("search", "--marketplaces", "jd"), "The list has 101 lookups. A batch takes up to 100"),
                ("h.txt", "Tarnfell\n", (), "A plain list needs --action"),
                ("i.txt", "Tarnfell\n", ("search",), "Line 1: search needs --marketplaces"),
                ("j.txt", "Tarnfell\n", ("search", "--marketplaces", "jd", "--sort", "newest"), "--sort does not apply"),
                ("k.txt", "", ("product",), "contains no lookups"), ("l.txt", b"\xff\xfe\xff\x00", ("product",), "not text in UTF-8"),
                ("m.csv", "marketplace,id\njd,1,2\n", ("product",), "more cells"), ("n.jsonl", line(action="search", marketplaces=["ebay"], keyword="x"), (), "Unknown marketplace: ebay"),
                ("o.jsonl", line(marketplace="jd", id="1"), (), "This line has no action")):
            done, _ = self.sent(*args[:1], "--file", self.file(name, content), *args[1:])
            self.assertEqual((done.code, done.state), (2, "not_understood"), name)
            self.assertIn(words, done.data["message"], name)
        self.assertEqual(self.cli("batch", str(self.home / "absent.txt"), "--action", "product").code, 2)
        self.assertEqual(self.stub.log, [])

    def test_a_number_that_looks_rounded_is_pointed_out_before_paying(self):
        path = self.file("a.csv", "marketplace,id\ndouyin,3712345678901230000\n")
        done = self.cli("batch", path, "--action", "product")
        self.assertEqual((done.state, [m["code"] for m in done.data["messages"]]), ("approval_needed", ["other_site", "rounded_id"]))
        self.assertIn("3712345678901230000", done.data["messages"][1]["text"])

    def test_options_of_a_single_lookup(self):
        for args, words in ((("search", "x"), "search needs --marketplaces"), (("search", "--marketplaces", "jd"), "search needs a keyword"), (("search", "x", "--marketplaces", "jd", "--sort", "newest"), "search has no option called sort"),
                            (("product", "https://item.jd.com/1.html", "--id", "2"), "not both"), (("trending", "x", "--marketplaces", "pinduoduo"), "takes no keyword"), (("toys", "x"), "Unknown lookup: toys"), (("product",), "needs a link")):
            done = self.cli("quote", *args)
            self.assertEqual(done.code, 2, args)
            self.assertIn(words, done.data["message"])
        self.assertIn("in quotes", self.cli("run", "search", "Tarnfell", "cup", "--marketplaces", "jd").data["message"])
        self.assertEqual(self.cli("quote", "product", "--marketplace", "ebay", "--id", "1").code, 2)
        self.assertEqual(self.stub.log, [])
        self.cli("quote", "reviews", "--marketplace", "jd", "--id", "100012043978", "--sort", "newest", "--filter", "negative", "--same-sku", "--limit", "20")
        self.assertEqual(self.posts("/v1/quote")[-1][1], {"action": "reviews", "marketplace": "jd", "id": "100012043978", "limit": 20, "sort": "newest", "filter": "negative", "same_sku": True})
        shown = self.text("run", "reviews", "--marketplace", "jd", "--id", "100012043978", "--sort", "newest", "--filter", "negative", "--same-sku", "--limit", "20").err
        self.assertIn("reviews jd: 100012043978 (limit 20, sort newest, filter negative, same-sku)", shown)      # what is approved includes the options
        self.assertEqual(self.cli("quote", "trending", "--marketplaces", "pinduoduo").code, 0)
        # What a value may be is Fonsuma's business, and its answer is passed on.
        wrong = self.cli("quote", "search", "x", "--marketplaces", "jd", "--limit", "1000")
        self.assertEqual((wrong.code, wrong.data["error"]["code"]), (2, "bad_field"))
        self.assertTrue(re.search("1 to 100", wrong.data["message"]))
