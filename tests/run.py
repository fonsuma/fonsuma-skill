"""Runs every test. No network, no key, nothing to install.

    python3 tests/run.py            all tests
    python3 tests/run.py orders     only test_orders.py

The test process itself may only talk to this computer. The command under test runs behind the same rule, in guarded.py.
"""
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent


def main() -> int:
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(HERE))
    outside = []

    def audit(event, args):
        host = args[1][0] if event == "socket.connect" and isinstance(args[1], tuple) else args[0] if event == "socket.getaddrinfo" else None
        if host not in (None, "127.0.0.1", "::1", "localhost"):
            outside.append(host)
            raise AssertionError("tests may not use the network")

    sys.addaudithook(audit)
    names = [f"test_{name}" for name in sys.argv[1:]] or sorted(p.stem for p in HERE.glob("test_*.py"))
    result = unittest.TextTestRunner(verbosity=1).run(unittest.defaultTestLoader.loadTestsFromNames(names))
    print(f"Connections to other computers: {len(outside)}")
    return int(bool(outside) or not result.wasSuccessful())


if __name__ == "__main__":
    raise SystemExit(main())
