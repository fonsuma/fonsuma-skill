"""Installs the fonsuma command, or the Skill for an AI assistant. Nothing is downloaded.

    python3 install.py                      the command, as ~/.local/bin/fonsuma
    python3 install.py --prefix DIR         the command, as DIR/bin/fonsuma
    python3 install.py --skill DIR          the Skill, as DIR/fonsuma (for Claude Code: ~/.claude/skills)
    python3 install.py --uninstall          removes it again, with the same --prefix or --skill

Both are the same program with the same version number. The Skill carries its own copy, so it works without the command.
Installing again replaces the earlier version. Files that this script did not write are never changed or removed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
from typing import Dict, List, Optional

KIT = Path(__file__).resolve().parent
SKILL = KIT / "skills" / "fonsuma"
MANIFEST = "installed.json"
MARK = "# Installed by fonsuma install.py"


def stop(message: str) -> None:
    raise SystemExit(message)


def sources(skill: bool) -> Dict[str, Path]:
    """Every file to copy. A link could point anywhere, so there must not be one."""
    wanted = [SKILL / "scripts" / "run.py", *sorted((SKILL / "src" / "fonsuma").glob("*.py")), SKILL / "src" / "fonsuma" / "spec.json"]
    if skill:
        wanted += [SKILL / "SKILL.md", SKILL / "LICENSE", *sorted((SKILL / "references").glob("*.md"))]
    for path in wanted:
        if not path.is_file() or path.is_symlink():
            stop(f"{path} is missing or is a link. Get a complete copy of this folder.")
    return {path.relative_to(SKILL).as_posix(): path for path in wanted}


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def manifest(place: Path) -> Optional[dict]:
    try:
        found = json.loads((place / MANIFEST).read_text(encoding="utf-8"))
        return found if isinstance(found.get("files"), dict) else None
    except (OSError, ValueError, AttributeError):
        return None


def clear(place: Path) -> List[str]:
    """Removes what an earlier run of this script wrote and nobody changed since. Returns what it left alone."""
    known = manifest(place)
    if known is None:
        return [str(place)]
    left = []
    for name, was in known["files"].items():
        path = place / name
        if ".." in Path(name).parts or Path(name).is_absolute() or path.is_symlink() or path.is_file() and digest(path) != was:
            left.append(str(path))
        elif path.is_file():
            path.unlink()
    (place / MANIFEST).unlink()
    for folder in sorted((p for p in place.rglob("*") if p.is_dir() and not p.is_symlink()), reverse=True):
        if not any(folder.iterdir()):
            folder.rmdir()
    if place.is_dir() and not any(place.iterdir()):
        place.rmdir()
    elif place.is_dir():
        left += [str(p) for p in sorted(place.rglob("*")) if p.is_file() and str(p) not in left]
    return left


def put(place: Path, files: Dict[str, Path], version: str) -> None:
    """Writes the new copy beside the old one and swaps them, so that there is never half a program."""
    if place.exists() and manifest(place) is None:
        stop(f"{place} already exists and was not installed by this script. Nothing was changed.")
    fresh = place.with_name(f"{place.name}.new-{os.getpid()}")
    fresh.mkdir(parents=True)
    for name, source in files.items():
        (fresh / name).parent.mkdir(parents=True, exist_ok=True)
        (fresh / name).write_bytes(source.read_bytes())
    (fresh / MANIFEST).write_text(json.dumps({"version": version, "files": {name: digest(fresh / name) for name in files}}, indent=1) + "\n", encoding="utf-8")
    old = place.with_name(f"{place.name}.old-{os.getpid()}")
    if place.exists():
        place.rename(old)
    fresh.rename(place)
    if old.exists():
        for name in clear(old):
            print(f"Kept a file that was changed or added by hand: {name}")


def ours(command: Path) -> bool:
    try:
        return MARK in command.read_text(encoding="utf-8")
    except (OSError, ValueError):
        return False


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    where = parser.add_mutually_exclusive_group()
    where.add_argument("--prefix", type=Path, metavar="DIR", help="folder for the command (default ~/.local)")
    where.add_argument("--skill", type=Path, metavar="DIR", help="folder that holds the assistant's Skills")
    parser.add_argument("--uninstall", action="store_true", help="remove instead of install")
    args = parser.parse_args()
    if sys.version_info < (3, 9):
        stop("fonsuma needs Python 3.9 or later.")
    if os.name == "nt" and not args.skill:
        stop("This script writes a command for macOS and Linux. On Windows, run the program directly: py -3 skills\\fonsuma\\scripts\\run.py --version")

    prefix = (args.prefix or Path.home() / ".local").expanduser().absolute()
    place = args.skill.expanduser().absolute() / "fonsuma" if args.skill else prefix / "lib" / "fonsuma"
    command = None if args.skill else prefix / "bin" / "fonsuma"

    if args.uninstall:
        if manifest(place) is None:
            stop(f"Nothing that this script installed was found in {place}.")
        if command and ours(command):
            command.unlink()
        for name in clear(place):
            print(f"Kept a file that was changed or added by hand: {name}")
        print(f"Removed fonsuma from {command or place}.")
        print("The record of your orders was kept, because an open order may still need it. README.md says where it is.")
        return 0

    if command and (command.exists() or command.is_symlink()) and not ours(command):
        stop(f"{command} already exists and is another program. Nothing was changed.")
    files = sources(bool(args.skill))
    version = subprocess.run([sys.executable, "-IB", str(files["scripts/run.py"]), "--version"], capture_output=True, text=True, check=True).stdout.split()[-1]
    put(place, files, version)
    runner = place / "scripts" / "run.py"
    if command:
        command.parent.mkdir(parents=True, exist_ok=True)
        # The Python that ran this script, or any other one if that is gone after an upgrade.
        text = f"#!/bin/sh\n{MARK}\npython={shlex.quote(sys.executable)}\n[ -x \"$python\" ] || python=python3\nexec \"$python\" -IB {shlex.quote(str(runner))} \"$@\"\n"
        beside = command.with_name(f".fonsuma.new-{os.getpid()}")
        beside.write_text(text, encoding="utf-8")
        beside.chmod(0o755)
        os.replace(beside, command)
    check = subprocess.run([str(command), "--version"] if command else [sys.executable, "-IB", str(runner), "--version"], capture_output=True, text=True)
    if check.returncode or check.stdout.strip() != f"fonsuma {version}":
        stop(f"The copy in {place} does not run: {check.stderr.strip()[-300:]}")
    print(f"Installed fonsuma {version}: {command or place}")
    if command and str(command.parent) not in os.environ.get("PATH", "").split(os.pathsep):
        print(f"{command.parent} is not in your PATH. Add it, or type the whole path.")
    if args.skill:
        print("Start a new chat in your assistant so that it finds the Skill.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
