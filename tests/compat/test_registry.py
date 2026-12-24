# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from pathlib import Path

from tests.compat.registry import Row, TIERS, check_registry, load_registry, scan_versions

STABLE_FORMATS = {
    "analysis-report", "loop-envelope", "spec-check-file", "check-result", "simulate-manifest",
    "ir", "harness-output", "probe-config", "probe-recording",
}


def test_scan_sees_known_literals():
    scan = scan_versions()
    assert scan["loop_contract/envelope.py"] == {"1.0"}
    assert "1.12" in scan["ir/codec.py"]


def test_every_version_literal_in_src_is_registered():
    assert check_registry(scan_versions(), load_registry()) == []


def test_a_new_version_literal_must_be_registered(tmp_path):
    (tmp_path / "x.py").write_text('schema_version = "7.3"\n')
    scan = scan_versions(tmp_path)
    assert scan == {"x.py": {"7.3"}}
    problems = check_registry(scan, [Row("other", "1.0", "stable", ("y.py",))], src=tmp_path)
    assert any("x.py" in p and "7.3" in p for p in problems)


def test_registry_rejects_malformed_rows(tmp_path):
    (tmp_path / "a.py").write_text('schema_version = "1.0"\n')
    scan = scan_versions(tmp_path)
    rows = [Row("f", "1.0", "beta", ("a.py",)),
            Row("g", "1.0", "stable", ("a.py",)), Row("g", "1.0", "stable", ("a.py",)),
            Row("h", "1.0", "stable", ("missing.py",)),
            Row("i", "2.5", "stable", ("a.py",))]
    text = "\n".join(check_registry(scan, rows, src=tmp_path))
    for cause in ("unknown tier", "duplicate", "missing source", "does not contain"):
        assert cause in text, cause


def test_stable_rows_match_the_design():
    assert {r.format for r in load_registry() if r.tier == "stable"} == STABLE_FORMATS
    assert set(TIERS) == {"stable", "provisional", "internal"}
