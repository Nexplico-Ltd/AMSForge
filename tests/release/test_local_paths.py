# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Tracked text must not name a developer's home directory or private mount."""
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).parents[2]
LOCAL_PATH = re.compile(rb"/home\d*/[A-Za-z][\w.-]*/|/mnt/home\d*/|/Users/[A-Za-z][\w.-]*/")


def test_tracked_files_name_no_local_home_directory():
    names = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, check=True, capture_output=True).stdout
    found = []
    for name in filter(None, names.decode().split("\0")):
        path = ROOT / name
        if path.is_file():
            for number, line in enumerate(path.read_bytes().splitlines(), 1):
                if LOCAL_PATH.search(line):
                    found.append(f"{name}:{number}")
    assert found == []
