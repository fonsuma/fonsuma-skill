"""Runs the fonsuma command for a test, with two changes.

A connection to any other computer is an error, so a test can never reach the real service, whatever goes wrong.
Pauses are short, so that waiting for a lost order does not take a minute.
"""
from pathlib import Path
import sys
import time

HERE = ("127.0.0.1", "::1", "localhost")


def audit(event, args):
    if event == "socket.connect" and isinstance(args[1], tuple) and args[1][0] not in HERE or event == "socket.getaddrinfo" and args[0] not in HERE:
        sys.stderr.write(f"BLOCKED {event} {args[1] if event == 'socket.connect' else args[0]}\n")
        raise RuntimeError("tests may not use the network")


sys.addaudithook(audit)
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "fonsuma" / "src"))
from fonsuma import cli, client      # noqa: E402

client.pause = lambda seconds: time.sleep(min(seconds / 25, 0.4))
raise SystemExit(cli.main())
