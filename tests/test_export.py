"""Files: every digit survives, nothing becomes a formula, nothing is overwritten."""
from __future__ import annotations

import csv
import io
import json
import re

from base import Case      # puts the package on the path
from fonsuma import sheet

YES = ("--yes", "--max-credits", "200")
LONG = "3712345678901234000"


class Exports(Case):
    def bought(self, word="Tarnfell evil"):
        return self.cli("run", "search", word, "--marketplaces", "douyin", "--limit", "10", *YES).data["lookup_id"]

    def table(self, raw: bytes):
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"), "Excel shows Chinese as noise without this mark")
        return list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline="")))

    def test_long_numbers_and_formulas(self):
        """Once with a server that protects the cells itself, once with one that does not."""
        lookup = self.bought()
        for guarded in (True, False):
            self.stub.guard_exports = guarded
            name = f"out{guarded}.csv"
            done = self.cli("export", lookup, "--output", name)
            self.assertEqual((done.code, done.data["result"]["format"]), (0, "csv"))
            rows = self.table((self.home / name).read_bytes())
            self.assertEqual([r["id"] for r in rows], [f"'{int(LONG) + i}" for i in range(10)])
            self.assertEqual(rows[0]["title"], "'=HYPERLINK(\"http://evil.invalid\",\"免费\")")
            for r in rows:
                for v in r.values():
                    self.assertFalse(re.match(r"\s*[=+\-@＝＋－＠\t\r]", v), v)
                    self.assertFalse(re.fullmatch(r"\d{12,}", v), v)
            self.assertEqual((rows[0]["price"], rows[0]["credits"]), ("39.9", "64"))      # ordinary numbers stay numbers

    def test_jsonl_and_md(self):
        lookup = self.bought("Tarnfell")
        done = self.cli("export", lookup, "--output", "out.jsonl")
        self.assertEqual(done.code, 0)
        rows = [json.loads(x) for x in (self.home / "out.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([r["id"] for r in rows], [str(int(LONG) + i) for i in range(10)])
        shown = self.text("export", lookup, "--format", "md", "--fields", "id, title,price")
        self.assertEqual((shown.code, shown.out.splitlines()[0], shown.out.splitlines()[2]), (0, "| id | title | price |", f"| {LONG} | Tarnfell 保温杯 1 号 | 39.9 |"))

    def test_a_number_written_without_quotes_still_survives(self):
        self.assertEqual(json.loads(sheet.safe_jsonl(b'{"id":3712345678901234567,"n":12}\n')), {"id": "3712345678901234567", "n": 12})
        with self.assertRaises(ValueError):
            sheet.safe_jsonl(b"<html>\n")

    def test_what_a_spreadsheet_would_change(self):
        for cell in ("=1", "+1+1", "-1+1", "@A1", "\t=1", " =1", "＝1+1", "＋1", "3712345678901234567", "000000001002", "64512345678901234567e123", "+8613800000000", "-1234567890123"):
            self.assertEqual(sheet.safe_cell(cell), "'" + cell)
            self.assertEqual(sheet.safe_cell("'" + cell), "'" + cell)      # not twice
        for cell in ("", "0", "39.9", "-5", "12345678901", "2026-12-31", "Tarnfell 保温杯", "2万+", "https://item.jd.com/1.html"):
            self.assertEqual(sheet.safe_cell(cell), cell)

    def test_an_exported_list_can_be_looked_up(self):
        """Search, export two columns, and use the file as a list. The numbers arrive exactly as they were."""
        lookup = self.bought()
        self.cli("export", lookup, "--fields", "marketplace,id", "--output", "ids.csv")
        done = self.cli("quote", "product", "--file", "ids.csv")
        self.assertEqual((done.code, [x["id"] for x in self.posts("/v1/quote")[-1][1]["lookups"]]), (0, [str(int(LONG) + i) for i in range(10)]))

    def test_what_is_still_running_is_not_exported(self):
        """A file with half of the lookups would look like all of them."""
        self.stub.polls = 10 ** 6
        listed = self.file("ids.csv", "marketplace,id\njd,100000000001\njd,100000000011\n")
        for args in (("batch", listed, "--action", "product"), ("run", "search", "Tarnfell", "--marketplaces", "jd"), ("shop", "Tarnfell", "--marketplaces", "jd")):
            order = self.cli(*args, "--wait", "0", *YES).data["order"]
            done = self.cli("export", order, "--output", "out.csv")
            self.assertEqual((done.code, done.state, done.data["next"], (self.home / "out.csv").exists()), (7, "running", [f"fonsuma resume {order}"], False), args)
        self.assertEqual({r["state"] for r in self.record()}, {"accepted"})

    def test_files_are_not_overwritten(self):
        lookup = self.bought()
        self.file("mine.csv", "precious")
        done = self.cli("export", lookup, "--output", "mine.csv")
        self.assertEqual((done.code, (self.home / "mine.csv").read_text()), (2, "precious"))
        self.assertEqual(self.cli("export", lookup, "--output", "mine.csv", "--overwrite").code, 0)
        self.assertNotEqual((self.home / "mine.csv").read_text(encoding="utf-8"), "precious")
        self.assertEqual(self.cli("export", lookup, "--output", "no/such/folder.csv").code, 2)
        self.assertEqual(sorted(p.name for p in self.home.glob("*.part")) + sorted(p.name for p in self.home.glob(".*")), [])

    def test_a_file_cut_off_half_way_is_not_saved(self):
        lookup = self.bought()
        self.stub.fault("GET /v1/lookups/.*", "cut", times=9, claim=10 ** 7)
        done = self.cli("export", lookup, "--output", "out.csv")
        self.assertEqual((done.code, (self.home / "out.csv").exists()), (9, False))

    def test_something_that_is_not_a_table_is_not_saved(self):
        lookup = self.bought()
        self.stub.export = lambda *_: ("application/json", b'{"lookup_id":"x"}')
        done = self.cli("export", lookup, "--output", "out.csv")
        self.assertEqual((done.code, (self.home / "out.csv").exists()), (9, False))

    def test_a_batch_that_is_still_running(self):
        self.stub.polls = 10 ** 6
        path = self.file("ids.csv", "marketplace,id\njd,100000000001\njd,100000000011\n")
        started = self.cli("batch", path, "--action", "product", "--wait", "0", *YES)
        done = self.cli("export", started.data["batch_id"], "--output", "out.csv")
        self.assertEqual((done.code, done.state), (7, "running"))
        self.assertEqual([r["state"] for r in self.record()], ["accepted"])      # still open, so the command would continue it

    def test_a_batch_adds_up_in_a_file_too(self):
        path = self.file("ids.csv", "marketplace,id\njd,100000000001\njd,100000000001\njd,100000000011\n")
        done = self.cli("batch", path, "--action", "product", *YES)
        self.cli("export", done.data["batch_id"], "--output", "out.csv")
        rows = self.table((self.home / "out.csv").read_bytes())
        self.assertEqual(([r["credits"] for r in rows], done.data["credits"]["used"]), (["10", "0", "10"], 20))
