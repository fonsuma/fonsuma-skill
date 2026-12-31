"""Files that open correctly in a spreadsheet.

Fonsuma already writes long numbers as text and puts an apostrophe before anything that looks like a formula. The same
check runs again here before a file is saved, because a seller writes the titles and a spreadsheet runs formulas.
"""
from __future__ import annotations

import csv
import io
import json
import os
from pathlib import Path
import re
from typing import Any

from .client import read_json

# Spreadsheets also accept the full-width forms, which are common in Chinese titles.
_FORMULA = re.compile(r"\s*[=+\-@＝＋－＠\t\r\n]")
_PLAIN = re.compile(r"-?\d{1,11}(\.\d+)?")
# Twelve digits and more turn into 1.23E+11, sixteen and more lose their last digits, leading zeros vanish, 12e34 becomes a power.
_ALTERED = re.compile(r"\d{12,}|0\d+|\d+[eE]\d+")


def safe_cell(text: str) -> str:
    if text.startswith("'") or _PLAIN.fullmatch(text) and not _ALTERED.fullmatch(text):
        return text
    return "'" + text if _FORMULA.match(text) or _ALTERED.fullmatch(text) else text


def safe_csv(raw: bytes) -> bytes:
    """Starts with a byte order mark, without which Excel shows Chinese as noise."""
    csv.field_size_limit(2 ** 31 - 1)
    out = io.StringIO(newline="")
    writer = csv.writer(out, lineterminator="\r\n")
    for row in csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True):
        writer.writerow([safe_cell(cell) for cell in row])
    return b"\xef\xbb\xbf" + out.getvalue().encode("utf-8")


def safe_jsonl(raw: bytes) -> bytes:
    """Every line is one JSON object, with long numbers as text."""
    lines = []
    for line in raw.decode("utf-8-sig").splitlines():
        if line.strip():
            row: Any = read_json(line)
            if not isinstance(row, dict):
                raise ValueError("not an object")
            lines.append(json.dumps(row, ensure_ascii=False) + "\n")
    return "".join(lines).encode("utf-8")


def save(path: Path, content: bytes, replace: bool = False) -> None:
    """Never replaces a file unless asked to, and never leaves half of one behind."""
    if not replace:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
        try:
            with os.fdopen(fd, "wb") as out:
                out.write(content)
        except OSError:
            path.unlink()
            raise
        return
    beside = path.with_name(f".{path.name}.{os.getpid()}.part")
    save(beside, content)
    os.replace(beside, path)
