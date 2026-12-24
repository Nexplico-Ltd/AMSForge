# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import re
from pathlib import Path


ROOT = Path(__file__).parents[2]


def read(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def section(markdown: str, heading: str) -> str:
    start = markdown.index(heading)
    next_heading = markdown.find("\n## ", start + len(heading))
    return markdown[start:] if next_heading == -1 else markdown[start:next_heading]


def prose(markdown: str) -> str:
    return " ".join(markdown.split())


def test_prd_has_required_product_contract_sections():
    prd = read("docs/PRD.md")
    assert re.findall(r"^## .+$", prd, flags=re.MULTILINE) == [
        "## 1. Problem and Product Goal",
        "## 2. Product Boundary and Non-Goals",
        "## 3. Primary Users and User Stories",
        "## 4. Cross-Cutting Product Contracts",
        "## 5. Milestone Requirements and Exit Criteria",
        "## 6. Container and Reproducibility Requirements",
        "## 7. Quality Requirements",
        "## 8. Final MVP Acceptance Criteria",
        "## 9. Success Metrics",
        "## 10. Deliverables and Post-MVP Roadmap",
    ]


def test_prd_makes_product_sequence_authoritative_without_replacing_semantics():
    prd = read("docs/PRD.md")
    boundary = prose(section(prd, "## 2. Product Boundary and Non-Goals"))
    subset = prose(read("docs/VERILOG_AMS_SUBSET.md"))
    benchmark = prose(read("docs/CDR_BENCHMARK.md"))

    assert "# Verilog-AMS Supported Subset" in subset
    assert "**Version:** 0.1 planning baseline" in subset
    assert "Parsing alone is not support" in subset
    assert "# Analog CDR Reference Benchmark" in benchmark
    assert "v0.4 system acceptance test" in benchmark
    assert "MVP metrics:" in benchmark
    assert "v0.1 through v0.4 product delivery sequence" in boundary
    assert "is authoritative" in boundary
    assert "milestone or release labels" in boundary
    assert "do not override" in boundary
    assert "technical semantics" in boundary
    assert "remain authoritative" in boundary
    assert "docs/VERILOG_AMS_SUBSET.md" in boundary
    assert "docs/CDR_BENCHMARK.md" in boundary


def test_prd_declares_cumulative_milestones_and_only_v04_as_final_mvp():
    prd = read("docs/PRD.md")
    milestones = prose(section(prd, "## 5. Milestone Requirements and Exit Criteria"))
    acceptance = prose(section(prd, "## 8. Final MVP Acceptance Criteria"))

    assert "Milestones are cumulative" in milestones
    assert "### 5.1 v0.1" in milestones
    assert "### 5.2 v0.2" in milestones
    assert "### 5.3 v0.3" in milestones
    assert "### 5.4 v0.4" in milestones
    assert "v0.4 release is accepted as the final MVP" in acceptance
    assert "v0.5" not in acceptance
    assert "Agent Skill" not in acceptance


def test_prd_keeps_agent_skill_outside_mvp():
    prd = read("docs/PRD.md")
    roadmap = prose(section(prd, "## 10. Deliverables and Post-MVP Roadmap"))
    assert "### v0.5 — Agent Skill (post-MVP)" in roadmap
    assert "must not bypass supported-subset checks" in roadmap


def test_every_cdr_mvp_metric_is_a_release_gate_with_documented_tolerance():
    prd = read("docs/PRD.md")
    acceptance = prose(section(prd, "## 8. Final MVP Acceptance Criteria"))
    required_metrics = [
        "acquisition/lock time",
        "steady-state frequency error",
        "phase-error statistics",
        "Vctrl trajectory error",
        "UP/DN activity statistics",
        "recovered-data correctness after acquisition",
    ]

    assert "Every CDR MVP metric" in acceptance
    assert "must meet its documented tolerance" in acceptance
    for metric in required_metrics:
        assert metric in acceptance


def test_prd_defines_complete_container_reproducibility_contract():
    prd = read("docs/PRD.md")
    container = prose(section(prd, "## 6. Container and Reproducibility Requirements"))

    assert "hpretl/iic-osic-tools" in container
    assert "image digest" in container
    assert "headless CI" in container
    assert "same CLI contracts" in container
    assert "compatible tool versions" in container
    assert (
        "must not silently substitute a different simulator semantic implementation"
        in container
    )
    for artifact in ("source", "AMS-IR", "generated artifacts", "traces", "reports"):
        assert artifact in container
    assert "explicit mounted or artifact directories" in container
    for metadata in (
        "AMSForge version",
        "Python version",
        "configuration hashes",
        "base image tag and digest",
        "simulator and compiler versions",
    ):
        assert metadata in container
    assert "Docker and Podman" in container
    assert "must not depend on the launcher" in container
    assert "license notices" in container
    assert "bundled tools or PDKs" in container


def test_prd_preserves_dedicated_technical_specifications():
    prd = read("docs/PRD.md")
    boundary = prose(section(prd, "## 2. Product Boundary and Non-Goals"))
    assert "docs/VERILOG_AMS_SUBSET.md" in boundary
    assert "docs/AMS_IR_SPEC.md" in boundary
    assert "docs/COSIM_PROTOCOL.md" in boundary
    assert "docs/CDR_BENCHMARK.md" in boundary
    assert "not duplicated" in boundary
