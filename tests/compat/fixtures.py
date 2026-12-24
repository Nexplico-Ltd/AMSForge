# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Fixture integrity and the additive-evolution check."""
import hashlib
from pathlib import Path

FIXTURES = Path(__file__).parent / "fixtures"


def kind(value) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, str):
        return "string"
    return "array" if isinstance(value, list) else "object"


def is_additive(baseline, current, path="") -> list:
    """Problems that make `current` not a structural superset of `baseline`."""
    here = path or "<root>"
    if kind(baseline) != kind(current):
        return [f"{here}: {kind(baseline)} became {kind(current)}"]
    problems = []
    if isinstance(baseline, dict):
        for key, value in baseline.items():
            if key not in current:
                problems.append(f"{here}: key {key!r} was removed")
            else:
                problems += is_additive(value, current[key], f"{path}/{key}")
    elif isinstance(baseline, list):
        for index, (old, new) in enumerate(zip(baseline, current)):
            problems += is_additive(old, new, f"{path}[{index}]")
    return problems


def _hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_sums(directory: Path) -> None:
    lines = [f"{_hash(p)}  {p.relative_to(directory).as_posix()}"
             for p in sorted(directory.rglob("*")) if p.is_file() and p.name != "SHA256SUMS"]
    (directory / "SHA256SUMS").write_text("\n".join(lines) + "\n")


def verify_sums(directory: Path) -> list:
    sums = directory / "SHA256SUMS"
    if not sums.exists():
        return [f"{directory}: SHA256SUMS is missing"]
    listed = {}
    for line in sums.read_text().splitlines():
        digest, _, name = line.partition("  ")
        listed[name] = digest
    problems = []
    for name, digest in listed.items():
        target = directory / name
        if not target.is_file():
            problems.append(f"{name}: listed but missing")
        elif _hash(target) != digest:
            problems.append(f"{name}: content changed")
    present = {p.relative_to(directory).as_posix() for p in directory.rglob("*")
               if p.is_file() and p.name != "SHA256SUMS"}
    problems += [f"{name}: not listed in SHA256SUMS" for name in sorted(present - set(listed))]
    return problems


def fixture_dirs() -> list:
    if not FIXTURES.exists():
        return []
    return sorted(p for fmt in FIXTURES.iterdir() if fmt.is_dir() for p in fmt.iterdir() if p.is_dir())
