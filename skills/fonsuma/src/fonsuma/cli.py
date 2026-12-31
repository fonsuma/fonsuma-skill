"""The fonsuma command. Reads the arguments, calls the order flow and prints either text or one JSON object.

Results go to standard output. Progress, quotes and questions go to standard error. With --json there is exactly one
object on standard output, whatever happens, and standard error stays quiet unless a person has to answer something.
"""
from __future__ import annotations

import argparse
import gettext
import os
from pathlib import Path
import re
import sys
import traceback
from typing import Any, List, Optional

from . import __version__
from .client import KEY_LIKE, Setup
from .commands import EXIT, Run, describe_input, guarded, hide, put_json
from .inputs import INTENTS, MODES, BadInput
from .words import ARGPARSE, HELP, Words


class Usage(Exception):
    pass


class Parser(argparse.ArgumentParser):
    def error(self, message: str) -> Any:      # type: ignore[override]
        raise Usage(message)


class Once(argparse.Action):
    """Two values for one option are ambiguous. Refuse them instead of keeping the last."""

    def __call__(self, parser: Any, namespace: Any, values: Any, option_string: Optional[str] = None) -> None:
        if getattr(namespace, f"_{self.dest}_given", False):
            raise BadInput("twice", name=option_string)
        setattr(namespace, f"_{self.dest}_given", True)
        setattr(namespace, self.dest, values)


# ---------- arguments ----------
def build(say: Words) -> Parser:
    def h(name: str) -> str:
        return say.pick(HELP, name).replace("%", "%%")

    def common(into: argparse.ArgumentParser, **default: Any) -> None:
        into.add_argument("--json", action="store_true", help=h("json"), **default)
        into.add_argument("--lang", choices=("en", "zh"), help=h("lang"), **default)
        into.add_argument("--timeout", type=float, metavar="SECONDS", help=h("timeout"), **default)
        into.add_argument("-h", "--help", action="help", help=h("help"))

    top = Parser(prog="fonsuma", description=h("about"), epilog=h("epilog"), add_help=False, allow_abbrev=False)
    common(top)
    top.add_argument("--version", action="version", version=f"fonsuma {__version__}", help=h("version"))
    after = Parser(add_help=False, allow_abbrev=False)
    common(after, default=argparse.SUPPRESS)
    commands = top.add_subparsers(dest="command", metavar="COMMAND", title=h("commands"), parser_class=Parser)

    def command(name: str) -> Parser:
        return commands.add_parser(name, help=h(f"c_{name}"), description=h(f"c_{name}"), parents=[after], add_help=False, allow_abbrev=False)

    def options(into: Parser, shared: bool = False) -> None:
        """The options of a lookup, named as in the API."""
        into.add_argument("--marketplaces", metavar="NAMES", action=Once, help=h("a_marketplaces"))
        if not shared:
            into.add_argument("--marketplace", metavar="NAME", action=Once, help=h("a_marketplace"))
            into.add_argument("--id", action=Once, help=h("a_id"))
            into.add_argument("--page", action=Once, help=h("a_page"))
            into.add_argument("--after", metavar="NUMBER", action=Once, help=h("a_after"))
        into.add_argument("--limit", type=int, metavar="N", action=Once, help=h("a_limit"))
        into.add_argument("--sort", action=Once, help=h("a_sort"))
        into.add_argument("--filter", action=Once, help=h("a_filter"))
        into.add_argument("--same-sku", action="store_true", help=h("a_same_sku"))
        into.add_argument("--min-price", type=float, metavar="CNY", action=Once, help=h("a_min_price"))
        into.add_argument("--max-price", type=float, metavar="CNY", action=Once, help=h("a_max_price"))

    def approval(into: Parser, either: Any = None) -> None:
        (either or into).add_argument("--yes", action="store_true", help=h("a_yes"))
        into.add_argument("--max-credits", type=int, metavar="N", action=Once, help=h("a_max_credits"))

    def waiting(into: Parser) -> None:
        into.add_argument("--wait", type=float, metavar="SECONDS", action=Once, help=h("a_wait"))

    p = command("capabilities")
    p.add_argument("--action", metavar="LOOKUP", help=h("a_only_action"))
    p.add_argument("--marketplace", metavar="NAME", help=h("a_only_marketplace"))
    p = command("check")
    p.add_argument("links", nargs="*", metavar="LINK", help=h("a_links"))
    p.add_argument("--file", help=h("a_check_file"))
    p.add_argument("--resolve", action="store_true", help=h("a_resolve"))
    p = command("shop")
    p.add_argument("words", metavar="KEYWORD", help=h("a_words"))
    p.add_argument("--mode", choices=MODES, default="full", action=Once, help=h("a_mode"))
    p.add_argument("--intent", choices=INTENTS, action=Once, help=h("a_intent"))
    p.add_argument("--marketplaces", metavar="NAMES", action=Once, help=h("a_only_there"))
    either = p.add_mutually_exclusive_group()
    either.add_argument("--quote-only", action="store_true", help=h("a_quote_only"))
    approval(p, either)
    waiting(p)
    p = command("quote")
    p.add_argument("action", nargs="?", metavar="LOOKUP", help=h("a_action"))
    p.add_argument("target", nargs="?", metavar="TARGET", help=h("a_target"))
    p.add_argument("--file", help=h("a_file"))
    p.add_argument("--format", choices=("text", "csv", "jsonl"), help=h("a_kind"))
    options(p)
    p = command("run")
    p.add_argument("action", metavar="LOOKUP", help=h("a_action"))
    p.add_argument("target", nargs="?", metavar="TARGET", help=h("a_target"))
    options(p)
    approval(p)
    waiting(p)
    p = command("batch")
    p.add_argument("file", metavar="FILE", help=h("a_list"))
    p.add_argument("--action", metavar="LOOKUP", action=Once, help=h("a_line_action"))
    p.add_argument("--format", choices=("text", "csv", "jsonl"), help=h("a_kind"))
    options(p, shared=True)
    p.add_argument("--skip-invalid", action="store_true", help=h("a_skip_invalid"))
    approval(p)
    waiting(p)
    p = command("status")
    p.add_argument("ref", nargs="?", metavar="NUMBER", help=h("a_ref"))
    p = command("get")
    p.add_argument("ref", metavar="NUMBER", help=h("a_remote"))
    p.add_argument("--wait", type=float, metavar="SECONDS", default=0.0, help=h("a_wait"))
    p = command("resume")
    p.add_argument("ref", nargs="?", metavar="NUMBER", help=h("a_ref"))
    waiting(p)
    p = command("find")
    p.add_argument("ref", nargs="?", metavar="NUMBER", help=h("a_ref"))
    p = command("missing")
    p.add_argument("ref", metavar="NUMBER", help=h("a_remote"))
    p.add_argument("--run", action="store_true", help=h("a_run"))
    approval(p)
    waiting(p)
    p = command("cancel")
    p.add_argument("ref", metavar="NUMBER", help=h("a_ref"))
    p = command("export")
    p.add_argument("ref", metavar="NUMBER", help=h("a_remote"))
    p.add_argument("--format", choices=("csv", "jsonl", "md"), help=h("a_format"))
    p.add_argument("--fields", metavar="NAMES", help=h("a_fields"))
    p.add_argument("--output", metavar="FILE", help=h("a_output"))
    p.add_argument("--overwrite", action="store_true", help=h("a_overwrite"))
    command("credits")
    return top


def language(argv: List[str]) -> str:
    """Needed before the arguments are parsed, because the parser speaks too."""
    for i, word in enumerate(argv):
        if word == "--lang=zh" or word == "--lang" and argv[i + 1:i + 2] == ["zh"]:
            return "zh"
    return "en"


def main(argv: Optional[List[str]] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    say, as_json = Words(language(argv)), "--json" in argv
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")

    def end(state: str, message: str) -> int:
        """An ending before, or outside, a run."""
        if as_json:
            put_json({"state": state, "exit_code": EXIT[state], "message": message})
        else:
            print(hide(message), file=sys.stderr)
        return EXIT[state]

    if any(KEY_LIKE.search(word) for word in argv):
        return end("not_understood", say("key_in_args"))
    run: Optional[Run] = None
    argparse._ = (lambda text: ARGPARSE.get(text, text)) if say.lang == "zh" else gettext.gettext      # type: ignore[attr-defined]
    try:
        parser = build(say)
        try:
            args = parser.parse_args(argv)
        except Usage as error:
            text = re.sub(r"^argument ([^:]+): ", r"\1：", str(error)) if say.lang == "zh" else str(error)
            if {"run", "quote", "shop"} & set(argv[:3]):
                loose = re.search(r"(?:unrecognized arguments: |无法识别的参数：)(?!-)", text)      # two words where one was expected
                text = say.sentences(text + ("。" if say.lang == "zh" else "."), say("use_quotes")) if loose else text
            return end("not_understood", text if as_json else f"{text}\nfonsuma --help")
        if not args.command:
            parser.print_help()
            return EXIT["not_understood"]
        run = Run(args, say, argv)
        return run.finish(guarded(run))
    except BadInput as error:
        return end("not_understood", describe_input(say, error))
    except Setup as error:
        return end("refused" if str(error) == "key_missing" else "not_understood", say(str(error)))
    except KeyboardInterrupt:
        order = run.orders.current if run else None
        if run:
            run.wipe()
        return end("interrupted", say("interrupted_plan" if order.kind == "plan" else "interrupted_order", order=order.key) if order and order.open else say("interrupted"))
    except BrokenPipeError:      # the reader went away, so the result was not delivered and the order stays open
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 141
    except Exception as error:      # noqa: BLE001 - a bug of ours, reported without values that could be private
        where = traceback.extract_tb(error.__traceback__)[-1]
        return end("unexpected", say.sentences(say("unexpected", why=f"{type(error).__name__}, {Path(where.filename).name}:{where.lineno}"), say("support")))
    finally:
        argparse._ = gettext.gettext      # type: ignore[attr-defined]
