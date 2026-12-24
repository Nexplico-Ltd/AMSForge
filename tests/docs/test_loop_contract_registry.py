# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
DOC = ROOT / "docs" / "LOOP_CONTRACT.md"
CODE = re.compile(r"\bAF\d{4}\b|\b(?:CHK|HAR)-[A-Z]+(?:-[A-Z]+)*\b")


def registered_codes():
    return set(re.findall(r"^\| `([^`]+)` \|", DOC.read_text(), re.MULTILINE))


def test_every_diagnostic_code_in_src_is_registered():
    emitted = set()
    for path in (ROOT / "src").rglob("*.py"):
        emitted.update(CODE.findall(path.read_text(encoding="utf-8")))
    assert emitted, "no codes found; the scan pattern is broken"
    assert emitted - registered_codes() == set()


def test_loop_contract_document_covers_the_contract():
    doc = DOC.read_text()
    for text in ("## Envelope", "## Status mapping", "## Code registry", "## Stability policy", "## The agent loop",
                 "--format envelope", "4096", "AF7001", "AF7006", "exit 2", "never edit",
                 "SPEC_CHECK.md"):
        assert text in doc, text
    assert "LOOP_CONTRACT.md" in (ROOT / "README.md").read_text()
    assert "LOOP_CONTRACT.md" in (ROOT / "docs" / "SPEC_CHECK.md").read_text()


def test_decision_and_roadmap_record_the_loop_contract():
    decisions = (ROOT / "docs" / "DECISIONS.md").read_text()
    assert "## ADR-044 ---" in decisions and "LOOP_CONTRACT.md" in decisions.split("## ADR-044 ---")[1]
    roadmap = (ROOT / "docs" / "ROADMAP.md").read_text().split("## v1.0 — Stable Engineering Workflow")[1].split("## M3.3")[0]
    assert "loop contract" in roadmap.lower() and "envelope" in roadmap.lower()
