# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Public release documentation must match the actual M4.1 package scope."""

from pathlib import Path
import re


ROOT = Path(__file__).parents[2]


def _read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def test_release_docs_match_distribution_and_supported_scope():
    readme = _read("README.md")
    install = _read("docs/INSTALLATION.md")
    security = _read("SECURITY.md")
    release = _read("docs/releases/1.0.0.md")
    checklist = _read("docs/release/CHECKLIST.md")
    docs = "\n".join((readme, install, security, release, checklist))

    assert "1.0.0" in docs
    assert ">=3.11" in install
    assert "wheel" in install.lower() and "sdist" in install.lower()
    assert "source checkout" in install.lower()
    assert "independent_initials.vams" in install
    assert "4096 UI" in release
    assert "noise-free" in release
    assert "VERILOG_AMS_SUBSET.md" in install
    assert "pending" in security.lower() or "reporting" in security.lower()
    assert "public CI" in checklist
    assert "pending" in release.lower() or "candidate" in release.lower()

    for path, content in (
        ("README.md", readme), ("docs/INSTALLATION.md", install),
        ("SECURITY.md", security), ("docs/releases/1.0.0.md", release),
        ("docs/release/CHECKLIST.md", checklist),
    ):
        for target in re.findall(r"\[[^\]]+\]\(([^)]+)\)", content):
            if target.startswith(("https://", "http://", "#")):
                continue
            assert (ROOT / path).parent.joinpath(target.split("#", 1)[0]).resolve().is_file(), (path, target)
