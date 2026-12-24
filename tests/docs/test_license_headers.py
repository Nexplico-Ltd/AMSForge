# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import subprocess
from pathlib import Path

ROOT = Path(__file__).parents[2]
HEADER_MARKER = "Licensed under the Apache License, Version"
SOURCE_SUFFIXES = {".py", ".sh"}
EXCLUDED_DIRS = {".worktrees"}


def tracked_source_files() -> list[Path]:
    output = subprocess.run(
        ["git", "ls-files"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    files = []
    for line in output.splitlines():
        path = Path(line)
        if path.suffix not in SOURCE_SUFFIXES:
            continue
        if EXCLUDED_DIRS.intersection(path.parts):
            continue
        files.append(ROOT / path)
    return files


def test_all_tracked_source_files_have_license_header():
    missing = [
        str(path.relative_to(ROOT))
        for path in tracked_source_files()
        if HEADER_MARKER not in path.read_text(encoding="utf-8")
    ]
    assert not missing, f"Missing Apache license header in: {missing}"
