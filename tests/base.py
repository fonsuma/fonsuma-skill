"""What every test shares: a stub server, an empty home folder and a way to run the command as a customer would.

After each test three promises are checked for everything that happened in it. The API key is nowhere in the output, the
arguments or any file. No order number was sent twice. And a shopping plan, which is continued by repeating it, was
always repeated exactly as it was approved.
"""
from __future__ import annotations

from collections import Counter
import json
import os
from pathlib import Path
import signal
import sqlite3
import subprocess
import sys
import tempfile
from typing import Any, Dict, List, Optional
import unittest

HERE = Path(__file__).resolve().parent
KIT = HERE.parent
SRC = KIT / "skills" / "fonsuma" / "src"
for path in (str(HERE), str(SRC)):
    if path not in sys.path:
        sys.path.insert(0, path)

from stub import ALPHA, BETA, Stub      # noqa: E402,F401

RUN = [sys.executable, "-IB", str(HERE / "guarded.py")]


class Done:
    def __init__(self, code: int, out: str, err: str) -> None:
        self.code, self.out, self.err = code, out, err

    @property
    def data(self) -> Dict[str, Any]:
        return json.loads(self.out)

    @property
    def state(self) -> str:
        return self.data["state"]


class Case(unittest.TestCase):
    maxDiff = None

    def setUp(self) -> None:
        self.stub = Stub()
        self.addCleanup(self.stub.stop)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name).resolve()
        self.seen: List[str] = []
        self.addCleanup(self.promises)      # runs before the two above, while the files still exist

    def promises(self) -> None:
        for key in (ALPHA, BETA):
            for text in self.seen:
                self.assertNotIn(key, text)
            for file in self.home.rglob("*"):
                if file.is_file():
                    self.assertNotIn(key.encode(), file.read_bytes(), file)
        sent = Counter(head.get("idempotency-key") for method, path, head, _ in self.stub.log if method == "POST" and path not in ("/v1/quote", "/v1/check", "/v1/shopping"))
        self.assertNotIn(None, sent, "an order left without a number")
        self.assertFalse([k for k, n in sent.items() if n > 1], "an order number was sent twice")
        self.assertFalse([path for method, path, _, _ in self.stub.log if method == "POST" and "?" in path], "parameters belong into the body, in the address they are ignored or refused")
        asked = [head.get("idempotency-key") for _, path, head, _ in self.stub.log if path == "/v1/requests"]
        self.assertFalse([k for k in asked if str(k).startswith("sp_")], "Fonsuma was asked about a plan as if it were an order, and would say that it never arrived")
        plans: Dict[str, Any] = {}
        for _, body in self.posts("/v1/shopping"):
            if "plan_id" in body:
                self.assertEqual(plans.setdefault(body["plan_id"], body), body, "a plan was repeated with other words")

    # ---------- running ----------
    def env(self, key: Optional[str] = ALPHA, **more: str) -> Dict[str, str]:
        out = {"HOME": str(self.home), "PATH": os.defpath, "LANG": "en_US.UTF-8", "FONSUMA_BASE_URL": self.stub.url, "FONSUMA_STATE_DIR": str(self.home / "state")}
        if key:
            out["FONSUMA_API_KEY"] = key
        return {**out, **more}

    def text(self, *args: str, key: Optional[str] = ALPHA, stdin: str = "", env: Optional[Dict[str, str]] = None) -> Done:
        p = subprocess.run([*RUN, *map(str, args)], cwd=self.home, env=self.env(key, **(env or {})), input=stdin, capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.seen += [*map(str, p.args), p.stdout, p.stderr]
        self.assertNotIn("BLOCKED", p.stderr)
        self.assertNotIn("Traceback", p.stderr)
        return Done(p.returncode, p.stdout, p.stderr)

    def cli(self, *args: str, stderr: bool = False, **how: Any) -> Done:
        """With --json, which must always give exactly one object, and nothing on standard error unless the test expects it."""
        done = self.text(*args, "--json", **how)
        if not stderr:
            self.assertEqual(done.err, "")
        self.assertEqual(done.data["exit_code"], done.code)
        return done

    def start(self, *args: str, key: str = ALPHA) -> subprocess.Popen:
        # A test run in the background ignores Ctrl-C, and so would everything it starts.
        listen = None if os.name == "nt" else lambda: signal.signal(signal.SIGINT, signal.SIG_DFL)
        p = subprocess.Popen([*RUN, *map(str, args), "--json"], cwd=self.home, env=self.env(key), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", preexec_fn=listen)
        self.addCleanup(lambda: (p.kill(), p.wait(), p.stdout.close(), p.stderr.close()))      # type: ignore[union-attr]
        return p

    # ---------- looking ----------
    def record(self) -> List[Dict[str, Any]]:
        path = self.home / "state" / "orders.sqlite3"
        if not path.exists():
            return []
        db = sqlite3.connect(str(path))
        db.row_factory = sqlite3.Row
        try:
            return [dict(r) for r in db.execute("SELECT * FROM orders ORDER BY created")]
        except sqlite3.OperationalError:      # the command is just creating it
            return []
        finally:
            db.close()

    def posts(self, path: str) -> List[Any]:
        return [(head, body) for method, p, head, body in self.stub.log if method == "POST" and p == path]

    def calls(self) -> List[str]:
        return [f"{method} {path.split('?')[0]}" for method, path, _, _ in self.stub.log]

    def file(self, name: str, content: Any) -> str:
        path = self.home / name
        path.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
        return str(path)
