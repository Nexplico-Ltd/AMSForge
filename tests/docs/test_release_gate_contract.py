# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def read(name):
    return (ROOT / name).read_text()


def test_adr_047_records_the_release_gate():
    section = read("docs/DECISIONS.md").split("## ADR-047 ---")[1]
    for text in ("1.0.0", "loop", "COMPATIBILITY.md", "first public release", "profiles"):
        assert text in section, text


def test_roadmap_release_claim_names_the_recorded_evidence():
    roadmap = read("docs/ROADMAP.md").split("## v1.0 — Stable Engineering Workflow")[1].split("## M3.3")[0]
    evidence = read("docs/release/CHECKLIST.md").split("## 1.0.0 release evidence")[1].split("\n## ")[0]
    commit = re.search(r"Released commit: `([0-9a-f]{40})`", evidence).group(1)
    assert "release gate" in roadmap.lower() and f"public commit `{commit[:7]}`" in roadmap
    assert "Full qualification: run" in evidence and "Public CI: run" in evidence
    assert len(re.findall(r"`[0-9a-f]{64}`", evidence)) == 2


def test_the_only_open_checklist_item_is_the_deferred_image_evidence():
    required, deferred = read("docs/release/CHECKLIST.md").split("### Deferred: required before any tool image")
    assert "- [ ]" not in required
    assert deferred.count("- [ ]") == 1 and "license evidence for the pinned tool image" in deferred


def test_checklist_has_both_sections_and_the_loop_gate():
    checklist = read("docs/release/CHECKLIST.md")
    assert "## Agent-verifiable gates" in checklist and "## Owner actions" in checklist
    assert "tests/container/test_loop_gate.py" in checklist and "tests/compat" in checklist


def test_handoff_names_the_candidate_notes():
    assert "docs/releases/1.0.0.md" in read("docs/DEVELOPMENT_HANDOFF.md")


def test_qualification_runs_on_the_bump_revision():
    checklist = read("docs/release/CHECKLIST.md")
    assert "rehearsal" in checklist.lower() and "bump revision" in checklist
    assert "Amendment" in read("docs/DECISIONS.md").split("## ADR-047 ---")[1]
