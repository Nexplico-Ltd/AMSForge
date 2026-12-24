# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Schema-version scan and the registry table of docs/COMPATIBILITY.md."""
from dataclasses import dataclass
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src" / "amsforge"
DOC = ROOT / "docs" / "COMPATIBILITY.md"
TIERS = ("stable", "provisional", "internal")

_LINE = re.compile(r"(?i)schema|\bversion\b\s*=")
_LITERAL = re.compile(r"""['"](\d+\.\d+)['"]""")
_ROW = re.compile(r"^\|\s*`([^`]+)`\s*\|\s*`([^`]+)`\s*\|\s*([a-z]+)\s*\|\s*(.+?)\s*\|\s*$")


@dataclass(frozen=True)
class Row:
    format: str
    version: str
    tier: str
    sources: tuple


def scan_versions(src: Path = SRC) -> dict:
    found = {}
    for path in sorted(src.rglob("*.py")):
        versions = set()
        for line in path.read_text(encoding="utf-8").splitlines():
            if _LINE.search(line):
                versions.update(_LITERAL.findall(line))
        if versions:
            found[path.relative_to(src).as_posix()] = frozenset(versions)
    return found


def load_registry(doc: Path = DOC) -> list:
    text = doc.read_text(encoding="utf-8")
    section = text.split("\n## Registry", 1)[1].split("\n## ", 1)[0]
    rows = []
    for line in section.splitlines():
        match = _ROW.match(line)
        if match:
            sources = tuple(re.findall(r"`([^`]+)`", match.group(4)))
            rows.append(Row(match.group(1), match.group(2), match.group(3), sources))
    return rows


def _under(path: str, source: str) -> bool:
    return path.startswith(source) if source.endswith("/") else path == source


def covered(path: str, version: str, rows) -> bool:
    return any(r.version == version and any(_under(path, s) for s in r.sources) for r in rows)


def check_registry(scan: dict, rows, src: Path = SRC) -> list:
    problems = []
    seen = set()
    for row in rows:
        if row.tier not in TIERS:
            problems.append(f"unknown tier {row.tier!r} in row {row.format} {row.version}")
        if (row.format, row.version) in seen:
            problems.append(f"duplicate row {row.format} {row.version}")
        seen.add((row.format, row.version))
        for source in row.sources:
            if not (src / source).exists():
                problems.append(f"missing source {source} in row {row.format} {row.version}")
            elif not any(_under(p, source) and row.version in v for p, v in scan.items()):
                problems.append(f"row {row.format} {row.version}: {source} does not contain that version")
    for path, versions in scan.items():
        for version in sorted(versions):
            if not covered(path, version, rows):
                problems.append(f"{path}: version {version} has no registry row")
    return problems
