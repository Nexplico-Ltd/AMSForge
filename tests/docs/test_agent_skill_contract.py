# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
SKILLS = ROOT / "src" / "amsforge" / "agent_skills"


def test_harness_skill_front_matter_and_rules():
    text = (SKILLS / "amsforge-harness" / "SKILL.md").read_text()
    assert re.match(r"---\nname: amsforge-harness\ndescription: .+\n---\n", text)
    for needle in ("harness.py init", "harness.py stage", "harness.next", "fix_model", "stop_human", "proceed",
                   "never edit", "spec", "reference", "deck", "only when the human asked", "untrusted"):
        assert needle in text, needle
    procedure = (SKILLS / "amsforge-harness" / "references" / "procedure.md").read_text()
    for needle in ("HAR-LOCK", "HAR-ATTEMPTS", "attempt-01", "lock.json", "--expect-spec-sha256"):
        assert needle in procedure, needle


def test_agent_skill_doc_covers_install_and_trust_boundary():
    doc = (ROOT / "docs" / "AGENT_SKILL.md").read_text()
    for needle in ("amsforge skill install --dest", "amsforge skill list", "amsforge-harness", "lock.json",
                   "--expect-spec-sha256", "harness", "next_stage", "exit code", "same file permissions",
                   "HAR-LOCK", "docs/LOOP_CONTRACT.md"):
        assert needle in doc, needle
    assert "not included in the" not in doc


def test_decision_and_roadmap_record_the_skill():
    decisions = (ROOT / "docs" / "DECISIONS.md").read_text()
    assert "## ADR-045 ---" in decisions and "AGENT_SKILL.md" in decisions.split("## ADR-045 ---")[1]
    roadmap = (ROOT / "docs" / "ROADMAP.md").read_text().split("## v1.0 — Stable Engineering Workflow")[1].split("## M3.3")[0]
    assert "harness" in roadmap.lower()
    assert "amsforge skill install" in (ROOT / "README.md").read_text()
