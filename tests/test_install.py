"""A customer's first minute: an empty folder, no network, nothing else installed."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

from base import KIT, Case      # puts the package on the path
from fonsuma import __version__
from stub import ALPHA

SKILL = KIT / "skills" / "fonsuma"


@unittest.skipIf(os.name == "nt", "install.py is for macOS and Linux")
class Install(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.assertEqual(list(self.root.iterdir()), [])
        self.env = {"HOME": str(self.root / "home"), "PATH": os.defpath, "LANG": "en_US.UTF-8", "https_proxy": "http://127.0.0.1:9"}      # a download would fail

    def install(self, *args, code=0, kit=KIT):
        p = subprocess.run([sys.executable, "-IB", str(kit / "install.py"), *map(str, args)], cwd=self.root, env=self.env, capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, code, p.stdout + p.stderr)
        return p.stdout + p.stderr

    def version(self, *command):
        p = subprocess.run([*map(str, command), "--version"], cwd=self.root, env=self.env, capture_output=True, text=True, timeout=30)
        self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout.strip()

    def test_into_an_empty_directory(self):
        self.install("--prefix", self.root / "with a space")
        self.assertEqual(self.version(self.root / "with a space" / "bin" / "fonsuma"), f"fonsuma {__version__}")
        self.assertFalse(list(self.root.rglob("__pycache__")))
        self.assertFalse((self.root / "home").exists(), "something was written outside the chosen folder")

    def test_default_place_is_the_home_folder(self):
        self.assertIn("is not in your PATH", self.install())
        self.assertEqual(self.version(self.root / "home" / ".local" / "bin" / "fonsuma"), f"fonsuma {__version__}")

    def test_the_skill_alone_runs_and_has_the_same_version(self):
        self.install("--skill", self.root / "skills")
        skill = self.root / "skills" / "fonsuma"
        self.assertEqual(self.version(sys.executable, "-IB", skill / "scripts" / "run.py"), f"fonsuma {__version__}")
        self.assertEqual({p.relative_to(skill).as_posix() for p in skill.rglob("*") if p.is_file()} - {"installed.json"},
                         {p.relative_to(SKILL).as_posix() for p in SKILL.rglob("*") if p.is_file() and "__pycache__" not in p.parts})
        # Copying the folder by hand, or with another tool, gives the same thing.
        shutil.copytree(SKILL, self.root / "by hand" / "fonsuma", ignore=shutil.ignore_patterns("__pycache__"))
        self.assertEqual(self.version(sys.executable, "-IB", self.root / "by hand" / "fonsuma" / "scripts" / "run.py"), f"fonsuma {__version__}")

    def test_updating_replaces_and_keeps_what_is_not_ours(self):
        self.install("--prefix", self.root)
        lib = self.root / "lib" / "fonsuma"
        (lib / "notes.txt").write_text("mine")
        newer = self.root / "newer"
        shutil.copytree(KIT, newer, ignore=shutil.ignore_patterns("__pycache__", ".git"))
        init = newer / "skills" / "fonsuma" / "src" / "fonsuma" / "__init__.py"
        init.write_text(init.read_text().replace(f'"{__version__}"', '"9.9.9"'))
        said = self.install("--prefix", self.root, kit=newer)
        self.assertEqual(self.version(self.root / "bin" / "fonsuma"), "fonsuma 9.9.9")
        self.assertIn("notes.txt", said)
        self.assertEqual([p.read_text() for p in self.root.glob("lib/fonsuma.old-*/notes.txt")], ["mine"])

    def test_uninstall_removes_only_its_own_files(self):
        self.install("--prefix", self.root)
        self.install("--skill", self.root / "skills")
        (self.root / "bin" / "other").write_text("another program")
        (self.root / "skills" / "fonsuma" / "SKILL.md").write_text("changed by hand")
        self.install("--prefix", self.root, "--uninstall")
        self.assertIn("SKILL.md", self.install("--skill", self.root / "skills", "--uninstall"))
        self.assertEqual(sorted(p.relative_to(self.root).as_posix() for p in self.root.rglob("*") if p.is_file()), ["bin/other", "skills/fonsuma/SKILL.md"])
        self.install("--prefix", self.root, "--uninstall", code=1)

    def test_another_program_of_the_same_name_is_left_alone(self):
        (self.root / "bin").mkdir()
        (self.root / "bin" / "fonsuma").write_text("#!/bin/sh\necho other\n")
        (self.root / "skills" / "fonsuma").mkdir(parents=True)
        (self.root / "skills" / "fonsuma" / "SKILL.md").write_text("another Skill")
        self.assertIn("another program", self.install("--prefix", self.root, code=1))
        self.assertIn("not installed by this script", self.install("--skill", self.root / "skills", code=1))
        self.assertEqual((self.root / "bin" / "fonsuma").read_text(), "#!/bin/sh\necho other\n")
        self.assertEqual((self.root / "skills" / "fonsuma" / "SKILL.md").read_text(), "another Skill")
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), ["bin", "skills"])


@unittest.skipIf(os.name == "nt", "install.py is for macOS and Linux")
class Installed(Case):
    def test_the_installed_command_buys_and_the_skill_sees_its_order(self):
        """Command and Skill are one program with one order record: what one starts, the other can finish."""
        for args in (("--prefix", self.home), ("--skill", self.home / "skills")):
            subprocess.run([sys.executable, "-IB", str(KIT / "install.py"), *map(str, args)], check=True, capture_output=True, timeout=60)
        self.stub.polls = 10 ** 6
        started = subprocess.run([str(self.home / "bin" / "fonsuma"), "run", "search", "Tarnfell", "--marketplaces", "jd", "--yes", "--max-credits", "20", "--wait", "0", "--json"], env=self.env(), capture_output=True, text=True, timeout=60)
        self.assertEqual(started.returncode, 7, started.stderr)
        self.stub.lookups[self.stub.orders[0]]["polls"] = 1
        ended = subprocess.run([sys.executable, "-IB", str(self.home / "skills" / "fonsuma" / "scripts" / "run.py"), "resume", "--json"], env=self.env(ALPHA), capture_output=True, text=True, timeout=60)
        self.seen += [started.stdout, started.stderr, ended.stdout, ended.stderr]
        self.assertEqual((ended.returncode, json.loads(ended.stdout)["lookup_id"], len(self.stub.orders)), (0, self.stub.orders[0], 1))


class Version(unittest.TestCase):
    def test_there_is_one_version_number(self):
        self.assertRegex(__version__, r"^\d+\.\d+\.\d+$")
        self.assertEqual(re.findall(r'^\s+version: "([^"]+)"$', (SKILL / "SKILL.md").read_text(encoding="utf-8"), re.M), [__version__])
        project = (KIT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn('dynamic = ["version"]', project)
        self.assertIn('version = { attr = "fonsuma.__version__" }', project)
        self.assertNotIn(__version__, project)
        self.assertEqual([p for p in KIT.rglob("cli.py") if "build" not in p.parts], [SKILL / "src" / "fonsuma" / "cli.py"], "there must be only one copy of the program")
