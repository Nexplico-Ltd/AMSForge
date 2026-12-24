# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CODES = ("CHK-SPEC-INVALID", "CHK-SPEC-HASH", "CHK-RUN-INVALID", "CHK-RUN-UNSUPPORTED", "CHK-TRACE-INVALID",
         "CHK-SIGNAL-UNKNOWN", "CHK-SIGNAL-AMBIGUOUS", "CHK-WINDOW-EMPTY", "CHK-NO-CROSSING", "CHK-EDGE-POINTS",
         "CHK-LEVELS", "CHK-GAIN-DOMAIN", "CHK-REF-INVALID", "CHK-REF-HASH", "CHK-REF-SPAN", "CHK-OUTPUT", "CHK-IO")


def test_spec_check_usage_codes_and_limits_are_documented():
    readme = (ROOT / "README.md").read_text()
    doc = (ROOT / "docs/SPEC_CHECK.md").read_text()
    assert "amsforge check --run" in readme and "docs/SPEC_CHECK.md" in readme
    for code in CODES:
        assert code in doc, code
    for text in ("Exit 0", "Exit 1", "Exit 2", "wr_singlescale", "wr_vecnames", "pure-analog",
                 "does not hash trace.dat", "no time-shift tolerance"):
        assert text in doc, text


def test_spec_check_decision_and_roadmap_status_are_recorded():
    decisions = (ROOT / "docs/DECISIONS.md").read_text()
    assert "## ADR-043 ---" in decisions and "SPEC_CHECK.md" in decisions.split("## ADR-043 ---")[1]
    roadmap = (ROOT / "docs/ROADMAP.md").read_text().split("## v1.0 — Stable Engineering Workflow")[1].split("## M3.3")[0]
    assert "amsforge check" in roadmap and "pure-analog" in roadmap
