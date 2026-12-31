"""The documentation, both languages and the lookup list agree with the program."""
from __future__ import annotations

import ast
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import string
import subprocess
import unittest

from base import KIT, Case
from fonsuma import cli, inputs, show, words

PAGES = [KIT / "README.md", KIT / "README.zh-CN.md", KIT / "SECURITY.md", *sorted((KIT / "skills" / "fonsuma").rglob("*.md"))]
TABLES = {"TEXT": words.TEXT, "STATES": words.STATES, "PRICES": words.PRICES, "REASONS": words.REASONS, "ERRORS": words.ERRORS, "SIGNALS": words.SIGNALS, "FIELDS": words.FIELDS, "HELP": words.HELP}


def commands(text: str):
    """Every fonsuma command in a page, from code blocks and from inline code."""
    for block in re.findall(r"```sh\n(.*?)```", text, re.S):
        yield from (x for x in block.splitlines() if x.startswith("fonsuma "))
    yield from re.findall(r"`(fonsuma [^`]+)`", text)


class Documentation(unittest.TestCase):
    def test_every_command_in_the_documentation_is_accepted(self):
        parser, count = cli.build(words.Words("en")), 0
        for page in PAGES:
            for command in commands(page.read_text(encoding="utf-8")):
                args = shlex.split(command)[1:]
                args = [{"LOOKUP": "search", "TARGET": "x", "KEYWORD": "x", "NUMBER": "lk_1", "LINK": "https://a", "FILE": "a.csv"}.get(a, a) for a in args if a != "[options]"]
                if args == ["--version"] or "--help" in args:
                    continue
                with self.subTest(page=page.name, command=command):
                    parsed = parser.parse_args(args)
                    if parsed.command in ("run", "quote") and parsed.action in inputs.ACTIONS and parsed.target not in (None, "x"):
                        inputs.single(parsed.action, parsed.target, {k: getattr(parsed, k) for k in inputs.OPTIONS})
                    if parsed.command == "shop":
                        inputs.shopping(parsed.words, parsed.mode, parsed.intent, parsed.marketplaces)
                    count += 1
        self.assertGreater(count, 40)

    def test_links_lead_somewhere(self):
        for page in PAGES:
            text = page.read_text(encoding="utf-8")
            heads = {re.sub(r"[^\w\- ]", "", h.lower()).replace(" ", "-") for h in re.findall(r"^#+ (.+)$", text, re.M)}
            for link in re.findall(r"\]\(([^)\s]+)\)", text):
                if link.startswith("https://"):
                    self.assertRegex(link, r"^https://fonsuma\.com(/|$)")
                elif link.startswith("#"):
                    self.assertIn(link[1:], heads, page)
                else:
                    self.assertTrue((page.parent / link).exists(), f"{page.name}: {link}")

    def test_both_introductions_say_the_same(self):
        shapes = []
        for name in ("README.md", "README.zh-CN.md"):
            text = (KIT / name).read_text(encoding="utf-8")
            shapes.append((len(re.findall(r"^#+ ", text, re.M)), [re.sub(r" --lang zh", "", c) for c in re.findall(r"```sh\n(.*?)```", text, re.S)]))
        self.assertEqual(*shapes)

    def test_skill_header(self):
        text = (KIT / "skills" / "fonsuma" / "SKILL.md").read_text(encoding="utf-8")
        head = re.match(r"---\nname: ([a-z0-9-]+)\ndescription: (.+)\nmetadata:\n  version: \"[^\"]+\"\n---\n", text)
        self.assertTrue(head)
        self.assertEqual(head[1], "fonsuma")      # the same as the folder
        self.assertLessEqual(len(head[2]), 1024)
        self.assertNotIn(": ", head[2])      # it would end the value early in YAML
        self.assertLess(len(text.splitlines()), 200)

    def test_the_skill_leaves_the_choice_of_marketplaces_to_fonsuma(self):
        """The same request must get the same marketplaces and the same quote as through MCP and in the console."""
        text = (KIT / "skills" / "fonsuma" / "SKILL.md").read_text(encoding="utf-8")
        for name in inputs.INTENTS + inputs.MODES:
            self.assertRegex(text, rf"`(?:--mode )?{name}`")
        self.assertNotRegex(text, r"the first \d")
        listed = [names for names in re.findall(r"--marketplaces ([\w,]+)", text) if "," in names]
        self.assertEqual(listed, [], "the Skill suggests a list of marketplaces")

    def test_exit_codes_and_states_are_documented(self):
        page = (KIT / "skills" / "fonsuma" / "references" / "orders.md").read_text(encoding="utf-8")
        for state, code in cli.EXIT.items():
            self.assertRegex(page, rf"(?m)^\| {code} \|.*`{state}`")
        notes = (KIT / "skills" / "fonsuma" / "references" / "results.md").read_text(encoding="utf-8")
        source = Path(show.__file__).read_text(encoding="utf-8")
        for code in set(re.findall(r'add\("([a-z_]+)", "n_', source)) - {"sum"}:
            self.assertIn(f"`{code}`", notes)
        for kind in words.PRICES:
            self.assertIn(f"| `{kind}` |", notes)

    def test_no_keys_and_no_other_addresses(self):
        for page in PAGES:
            text = page.read_text(encoding="utf-8")
            self.assertNotRegex(text, r"fsk_[A-Za-z0-9]{8}")
            self.assertLessEqual(set(re.findall(r"[\w.]+@[\w.]+\w", text)), {"support@fonsuma.com"})


class Wording(Case):
    def test_both_languages_have_the_same_blanks(self):
        for name, table in TABLES.items():
            for key, pair in table.items():
                blanks = [{b for _, b, _, _ in string.Formatter().parse(t) if b} for t in pair]
                self.assertEqual(*blanks, f"{name}.{key}")
                self.assertTrue(all(t.strip() for t in pair), key)

    def test_every_message_that_is_used_exists_and_every_one_is_used(self):
        folder = Path(cli.__file__).parent
        code = {p.name: p.read_text(encoding="utf-8") for p in folder.glob("*.py")}
        everything = "\n".join(v for k, v in code.items() if k != "words.py")
        for key in words.TEXT:
            self.assertRegex(everything, rf'"{key}"|"{key.split("_")[0]}_|f"n_|f"s_|needs_', key)
        for source in (v for k, v in code.items() if k != "words.py"):
            for node in ast.walk(ast.parse(source)):
                if isinstance(node, ast.Call) and node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                    called = node.func.id if isinstance(node.func, ast.Name) else node.func.attr if isinstance(node.func, ast.Attribute) else ""
                    if called in ("say", "Setup", "BadInput", "tell") and node.args[0].value != "progress":
                        self.assertIn(node.args[0].value, words.TEXT)

    def test_chinese_is_chinese_everywhere(self):
        """Every ending in Chinese, from help to a lost connection. Only names, numbers and commands are in Latin letters."""
        self.stub.fault("POST /v1/search", "lose", times=1)
        search = ("run", "search", "Tarnfell 保温杯", "--marketplaces", "jd,pinduoduo", "--lang", "zh")
        seen = [self.text(*args) for args in (
            ("--help", "--lang", "zh"), ("run", "--help", "--lang", "zh"), ("credits", "--lang", "zh"), ("status", "--lang", "zh"), search, (*search, "--yes", "--max-credits", "1"), (*search, "--yes"),
            (*search, "--yes", "--max-credits", "42"), ("resume", "--lang", "zh"), (*search, "--yes", "--max-credits", "42"), ("find", "--lang", "zh"), ("get", "lk_000000000", "--lang", "zh"), ("nope", "--lang", "zh"))]
        allowed = r"results\.csv|fonsuma|FONSUMA_[A-Z_]+|Fonsuma|Tarnfell|JSON|API|MCP|https?://\S+|--[a-z-]+|\b[A-Z]{2,}\b|(?:lk|bt|fz)[-_]\w+|csv|jsonl|text|\bmd\b|CSV|JSONL|en|zh|ID|NAMES?|next_page|batch|capabilities|[(\[]?(?:%s)\b|jd|pinduoduo|taobao|\$|y/N|marketplaces?" % "|".join([*inputs.ACTIONS, *inputs.MARKETPLACES, "status", "get", "resume", "find", "missing", "cancel", "export", "credits", "run", "quote", "check", "nope"])
        for done in seen:
            for line in (done.out + done.err).splitlines():
                rest = re.sub(allowed, " ", line)
                self.assertNotRegex(rest, r"[A-Za-z]{4,}", line)

    def test_an_unknown_code_is_shown_as_it_is(self):
        self.stub.fault("POST /v1/search", "refuse", status=409, code="something_new", message="A new rule.")
        for lang in ("en", "zh"):
            self.stub.faults[-1][2] = 1
            done = self.cli("run", "search", "x", "--marketplaces", "jd", "--yes", "--max-credits", "20", "--lang", lang)
            self.assertEqual((done.code, done.data["error"]["code"], done.data["message"]), (4, "something_new", "A new rule."))


class Website(unittest.TestCase):
    """Only inside the website repository. The published kit does not have these files."""

    def setUp(self):
        self.web = Path(os.environ.get("FONSUMA_WEB_SRC") or KIT.parent / "web" / "src")
        if not (self.web / "spec.mjs").exists() or not shutil.which("node"):
            self.skipTest("not in the website repository")

    def test_the_lookup_list_matches_the_website(self):
        p = subprocess.run(["node", str(KIT / "scripts" / "sync_spec.mjs"), "--check"], capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def ask_node(self, script: str):
        return json.loads(subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True, timeout=60).stdout)

    def test_the_website_describes_these_commands(self):
        """The pages about the command and the Skill, also while they are not published yet. The website's own tests compare
        its table of commands with cli.py. Here nothing may be described that does not exist."""
        pages = self.ask_node(f"import * as d from {json.dumps((self.web / 'docs.mjs').as_uri())}; console.log(JSON.stringify(d.KIT_DOCS ?? null))")
        if not pages:
            self.skipTest("the website has no such pages yet")
        text = json.dumps(pages, ensure_ascii=False).replace("\\\\\\n", " ").replace("\\n", "\n").replace('\\"', '"')
        parser, seen = cli.build(words.Words("en")), set()
        for command in re.findall(r"(?m)^(?:.*\")?(fonsuma [a-z]+(?: [^\n<]+?)?)(?:\",.*|\"\}.*)?$", text) + re.findall(r"<code>(fonsuma [^<]+)</code>", text):
            args = [{"ORDER_ID": "fz-3f9c2a", "LOOKUP_ID": "lk_1", "BATCH_ID": "bt_1"}.get(a, a) for a in shlex.split(command)[1:]]
            if args == ["--version"]:
                continue
            seen.add(args[0])
            with self.subTest(command=command):
                if len(args) > 1:
                    parser.parse_args(args)
        known = set(next(a for a in parser._actions if a.dest == "command").choices)
        self.assertEqual(seen - known, set())
        if known - seen:
            self.skipTest(f"KIT_DOCS in web/src/docs.mjs does not list yet: {', '.join(sorted(known - seen))}")

    def test_every_error_code_of_the_website_has_words_here(self):
        codes = self.ask_node(f"import * as s from {json.dumps((self.web / 'spec.mjs').as_uri())}; console.log(JSON.stringify((s.CODES ?? []).flatMap((r) => r[1].split(', '))))")
        elsewhere = {"bad_webhook", "not_received"}      # not used here, or answered in its own way
        self.assertEqual(set(codes) - set(words.ERRORS) - elsewhere, set())

    def test_every_signal_of_the_website_has_words_here(self):
        codes = self.ask_node(f"import * as s from {json.dumps((self.web / 'spec.mjs').as_uri())}; console.log(JSON.stringify(s.SIGNALS.flatMap((r) => r[0].split(', '))))")
        self.assertEqual(set(codes), set(words.SIGNALS))

    def test_the_stub_routes_and_charges_as_the_website_says(self):
        script = f"import {{ API, cr }} from {json.dumps((self.web / 'catalog.mjs').as_uri())}; console.log(JSON.stringify(Object.fromEntries(Object.entries(API).map(([k, v]) => [({{xhs:'xiaohongshu',pdd:'pinduoduo'}})[k] || k, Object.fromEntries(Object.entries(v.calls).map(([a, c]) => [a, [cr(c.c), c.per]]))]))))"
        real = json.loads(subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, check=True, timeout=60).stdout)
        from stub import PRICES, ROUTES
        for m, lookups in PRICES.items():
            for a, price in lookups.items():
                self.assertEqual(list(price), real[m][a], f"{m} {a}")
        routes = self.ask_node(f"import * as s from {json.dumps((self.web / 'spec.mjs').as_uri())}; console.log(JSON.stringify(Object.fromEntries(Object.entries(s.SHOPPING_INTENTS).map(([k, r]) => [k, [r.go, r.quick]]))))")
        self.assertEqual({k: [go, few] for k, (go, few, _) in ROUTES.items()}, routes)
