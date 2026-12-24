# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
POLICY = (ROOT / "docs" / "COMPATIBILITY.md").read_text()


def test_policy_document_has_every_section():
    for text in ("## Tiers", "## Version rules", "## Output and input formats", "## Deprecation",
                 "## Migration notes", "## Supported environment", "## Registry", "## Frozen fixtures",
                 "AF9xxx", "44.2", "3.11", "ADR-046"):
        assert text in POLICY, text


def test_deprecation_table_is_present_and_empty():
    section = POLICY.split("## Deprecation")[1].split("\n## ")[0]
    rows = [line for line in section.splitlines() if line.startswith("|")]
    assert len(rows) == 2 and rows[0].startswith("| Surface |"), rows  # header and separator only


def test_other_documents_link_the_policy():
    for name in ("README.md", "docs/LOOP_CONTRACT.md", "docs/AMS_IR_SPEC.md", "docs/AGENT_SKILL.md"):
        assert "COMPATIBILITY.md" in (ROOT / name).read_text(), name


def test_decision_and_roadmap_record_the_policy():
    decisions = (ROOT / "docs" / "DECISIONS.md").read_text()
    assert "## ADR-046 ---" in decisions and "COMPATIBILITY.md" in decisions.split("## ADR-046 ---")[1]
    roadmap = (ROOT / "docs" / "ROADMAP.md").read_text().split("## v1.0 — Stable Engineering Workflow")[1].split("## M3.3")[0]
    assert "is planned" not in roadmap and "COMPATIBILITY.md" in roadmap


def test_environment_versions_match_the_container_runtime():
    runtime = (ROOT / "docs" / "CONTAINER_RUNTIME.md").read_text()
    environment = POLICY.split("## Supported environment")[1].split("\n## ")[0]
    for tool, version in (("ngspice", re.search(r"ngspice-(\d+\.\d+)", runtime).group(1)),
                          ("OpenVAF", re.search(r"OpenVAF (\d+\.\d+\.\d+)", runtime).group(1))):
        assert f"{tool} {version}" in environment, (tool, version)


def test_every_stable_cli_command_is_documented_in_the_policy():
    for command in ("analyze", "compile", "simulate", "check", "skill list|install"):
        assert command in POLICY, command
