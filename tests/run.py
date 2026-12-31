"""Runs every test. No network, no key, nothing to install.

    python3 tests/run.py            all tests, each file in its own process, side by side
    python3 tests/run.py orders     only test_orders.py

The test process itself may only talk to this computer. The command under test runs behind the same rule, in guarded.py.
"""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import os
import re
import subprocess
import sys
import unittest

HERE = Path(__file__).resolve().parent


def some(names) -> int:
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(HERE))
    outside = []

    def audit(event, args):
        host = args[1][0] if event == "socket.connect" and isinstance(args[1], tuple) else args[0] if event == "socket.getaddrinfo" else None
        if host not in (None, "127.0.0.1", "::1", "localhost"):
            outside.append(host)
            raise AssertionError("tests may not use the network")

    sys.addaudithook(audit)
    result = unittest.TextTestRunner(verbosity=1).run(unittest.defaultTestLoader.loadTestsFromNames([f"test_{name}" for name in names]))
    print(f"Connections to other computers: {len(outside)}")
    return int(bool(outside) or not result.wasSuccessful())


def everything() -> int:
    files = sorted(HERE.glob("test_*.py"), key=lambda path: -path.stat().st_size)      # the long ones first
    command = [sys.executable, "-B", str(HERE / "run.py")]
    with ThreadPoolExecutor(os.cpu_count() or 2) as pool:
        ended = list(pool.map(lambda path: subprocess.run([*command, path.stem[len("test_"):]], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace"), files))
    ran, failed = 0, []
    for path, one in zip(files, ended):
        count = re.search(r"^Ran (\d+) tests? ", one.stdout, re.M)
        ran += int(count[1]) if count else 0
        if one.returncode or not count or not int(count[1]):
            failed.append(path.name)
            print(one.stdout)
    print(f"Ran {ran} tests in {len(files)} files. " + (f"Failed: {', '.join(failed)}" if failed else "All passed, without a connection to another computer."))
    return int(bool(failed))


if __name__ == "__main__":
    raise SystemExit(some(sys.argv[1:]) if len(sys.argv) > 1 else everything())
