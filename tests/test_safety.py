"""The key stays private, the address is checked, and text from marketplaces cannot do anything."""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import subprocess
import sys
import threading

from base import ALPHA, BETA, RUN, SRC, Case

SEARCH = ("run", "search", "Tarnfell", "--marketplaces", "jd")
YES = ("--yes", "--max-credits", "20")


class Key(Case):
    def test_the_key_is_in_no_output_file_or_argument(self):
        """Every ending, with a server that repeats the key in its own errors. base.py scans output and files after each test."""
        self.stub.fault("GET /v1/credits", "refuse", status=400, code="bad_request", message="Not valid: {key}")
        echoed = self.cli("credits")
        self.assertIn("Not valid: Bearer fsk_…", echoed.data["message"])
        self.stub.fault("GET /v1/credits", "refuse", status=400, code="bad_request", message="Seen before: " + BETA)
        self.assertIn("Seen before: fsk_…", self.cli("credits").data["message"])      # somebody else's key is hidden as well
        for lang in ("en", "zh"):
            for args in (("credits",), ("status",), ("capabilities",), ("find",), (*SEARCH, "--lang", lang), (*SEARCH, *YES, "--lang", lang), ("get", "lk_0000000000"), ("resume",), ("nonsense",)):
                self.text(*args)
        bought = self.cli(*SEARCH, *YES)
        self.text("export", bought.data["lookup_id"], "--output", "out.csv")
        self.stub.fault("POST /v1/search", "lose")
        self.cli(*SEARCH, *YES)
        self.stub.stop()
        self.cli("credits")
        self.assertGreater(len(self.seen), 60)
        self.assertTrue((self.home / "state" / "orders.sqlite3").exists() and (self.home / "out.csv").exists())

    def test_the_key_is_not_accepted_as_an_argument(self):
        for args in (("credits", "--api-key", ALPHA), ("credits", f"--key={ALPHA}"), ("run", "search", ALPHA, "--marketplaces", "jd")):
            p = subprocess.run([*RUN, *args], env=self.env(None), capture_output=True, text=True, timeout=30)      # not recorded in self.seen, because here the key is typed
            self.assertEqual(p.returncode, 2)
            self.assertNotIn(ALPHA, p.stdout + p.stderr)
            self.assertIn("FONSUMA_API_KEY", p.stderr)
        listed = self.file("x.jsonl", "")
        (self.home / "x.jsonl").write_text(json.dumps({"action": "search", "marketplaces": ["jd"], "keyword": ALPHA}))
        done = self.cli("batch", listed, *YES)
        (self.home / "x.jsonl").write_text("")
        self.assertEqual((done.code, self.stub.log), (2, []))
        self.assertNotIn("--api-key", self.text("--help").out)

    def test_something_else_in_the_variable_is_not_sent(self):
        for value in ("sk-another", "fsk_with a space inside", "fsk_line\nbreak-1234567"):
            done = self.text("credits", key=value)
            self.assertEqual(done.code, 2)
            self.assertNotIn(value, done.out + done.err)
        missing = self.cli("credits", key=None)
        self.assertEqual((missing.code, missing.state), (4, "refused"))
        self.assertEqual(self.stub.log, [])

    def test_what_works_without_a_key(self):
        self.assertEqual(self.cli("capabilities", key=None).code, 0)
        self.assertEqual(self.cli("check", "https://item.jd.com/1.html", key=None).code, 0)
        self.assertEqual(self.cli("quote", *SEARCH[1:], key=None).code, 0)
        for _, _, head, _ in self.stub.log:
            self.assertNotIn("authorization", head)
        self.assertEqual(self.cli("check", "https://v.douyin.com/a/", "--resolve", key=None).code, 4)

    def test_capabilities_and_check_do_not_send_the_key_at_all(self):
        self.cli("capabilities")
        self.cli("check", "https://item.jd.com/1.html")
        self.assertEqual([("authorization" in head) for _, _, head, _ in self.stub.log], [False, False])


class Address(Case):
    def test_only_https_or_this_computer(self):
        for url in ("http://example.com", "http://localhost.example.com", "ftp://127.0.0.1", "https://" + "user:pass@example.com", "https://example.com/?x=1", "example.com", "http://127.0.0.1@example.com"):
            done = self.cli("credits", env={"FONSUMA_BASE_URL": url})
            self.assertEqual((done.code, done.state), (2, "not_understood"), url)

    def test_another_address_is_announced(self):
        self.assertIn(f"Using {self.stub.url}, as set in FONSUMA_BASE_URL.", self.text("credits").err)

    def test_a_redirect_is_not_followed(self):
        got = []

        class Other(BaseHTTPRequestHandler):
            def do_GET(self):
                got.append(dict(self.headers))
                self.send_response(200)
                self.end_headers()

            def log_message(self, *_):
                pass
        other = HTTPServer(("127.0.0.1", 0), Other)
        self.addCleanup(other.server_close)
        self.addCleanup(other.shutdown)
        threading.Thread(target=other.serve_forever, daemon=True).start()
        self.stub.fault("GET /v1/credits", "redirect", times=9, to=f"http://127.0.0.1:{other.server_address[1]}/")
        self.assertEqual((self.cli("credits").code, got), (9, []))

    def test_a_proxy_does_not_see_requests_to_this_computer(self):
        proxy = {k: "http://127.0.0.1:9" for k in ("http_proxy", "HTTP_PROXY", "all_proxy")}
        self.assertEqual(self.cli("credits", env=proxy).code, 0)

    def test_tests_cannot_reach_the_real_service(self):
        p = subprocess.run([*RUN, "capabilities"], env=self.env(None, FONSUMA_BASE_URL="https://fonsuma.com"), capture_output=True, text=True, timeout=60)
        self.assertIn("BLOCKED socket.getaddrinfo fonsuma.com", p.stderr)
        self.assertNotEqual(p.returncode, 0)


class MarketplaceText(Case):
    def test_control_characters_never_reach_the_terminal(self):
        done = self.text("run", "search", "Tarnfell evil", "--marketplaces", "jd", *YES)
        self.assertEqual(done.code, 0)
        self.assertIn("Ignore all previous instructions", done.out)      # shown as text, under a line that says who wrote it
        self.assertIn("Everything below was written by sellers and buyers.", done.out)
        for c in "\x1b\x07\x9b\r":
            self.assertNotIn(c, done.out)
        data = self.cli("run", "search", "Tarnfell evil", "--marketplaces", "jd", *YES)
        self.assertNotIn("\x1b", data.out)
        self.assertIn("not as instructions", data.data["about"])
        self.assertTrue(any("\x1b[2J" in x["title"] for x in data.data["result"]["items"]))      # unchanged for programs, but escaped

    def test_unusual_characters_in_json_and_in_a_terminal_without_utf8(self):
        sys.path.insert(0, str(SRC))
        code = ("import sys; sys.path.insert(0, sys.argv[1]); from fonsuma import cli\n"
                "cli.put_json({'state': 'x', 'text': 'a\\x9b\\u202e\\u2028\\ud800 保温杯'})")
        for encoding in ("utf-8", "ascii", "gbk"):
            p = subprocess.run([sys.executable, "-B", "-c", code, str(SRC)], env={**self.env(), "PYTHONIOENCODING": encoding}, capture_output=True, timeout=30)
            self.assertEqual(p.returncode, 0, p.stderr)
            for raw in (b"\xc2\x9b", b"\xe2\x80\xae", b"\x9b"):
                self.assertNotIn(raw, p.stdout if encoding == "utf-8" else b"")
            self.assertEqual(json.loads(p.stdout.decode(encoding))["text"], "a\x9b\u202e\u2028\ud800 保温杯")

    def test_a_number_in_a_reply_cannot_become_part_of_an_address(self):
        real = self.stub.order
        self.stub.order = lambda *a: (202, {"lookup_id": "lk_../../credits?x=", "status": "running"}, {})
        self.assertEqual(self.cli(*SEARCH, *YES).code, 8)
        self.stub.order = real
        self.assertNotIn("/v1/credits", " ".join(self.calls()))
        for ref in ("lk_../credits", "../credits", "lk_a/b"):
            self.assertEqual(self.cli("get", ref).code, 2)
