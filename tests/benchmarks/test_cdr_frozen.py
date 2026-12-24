# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import json
from pathlib import Path
import platform
import shutil
import tarfile

import pytest

from benchmarks.cdr.reference.generate import can_regenerate_frozen, generate, verify_frozen


ROOT = Path(__file__).parents[2] / "benchmarks/cdr"


def test_frozen_reference_has_complete_hashes_and_finite_budget_margin():
    provenance = verify_frozen(ROOT)
    policy = json.loads((ROOT / "policy.json").read_text())
    assert provenance["generated_before_dut_cdr"] is False
    assert provenance["generation_context"] == "approved_reference_repair"
    assert provenance["generated_before_qualification"] is True
    assert provenance["uncertainty_envelope"]["clock_edge_seconds"] > 0
    mapping = {
        "acquisition_seconds": "acquisition_seconds",
        "steady_state_frequency_ppm": "frequency_ppm",
        "phase_peak_seconds": "phase_seconds",
        "activity_seconds_per_window": "activity_seconds",
        "activity_pulses_per_window": "activity_pulses",
    }
    for budget_name, envelope_name in mapping.items():
        budget = policy["comparison"][budget_name]
        assert budget >= 10 * provenance["uncertainty_envelope"][envelope_name]
        assert budget <= policy["engineering_limits"][budget_name]
    assert policy["comparison"]["control_volts"]["absolute"] >= 10 * provenance["uncertainty_envelope"]["control_volts"]
    assert policy["comparison"]["control_volts"]["absolute"] <= policy["engineering_limits"]["control_volts"]
    assert policy["comparison"]["recovered_bit_errors"] == 0


def test_clean_reference_regeneration_matches_committed_canonical_bytes(tmp_path):
    if not can_regenerate_frozen(ROOT):
        pytest.skip("canonical regeneration requires the recorded Python interpreter")
    report = generate(tmp_path / "recreated", ROOT / "scenario.json", ROOT / "policy.json",
                      generation_context="approved_reference_repair")
    assert report["gate_passed"] is True
    for candidate, frozen in (
        ("stimulus.json", "stimulus.json"),
        ("stimulus.ndjson", "stimulus.ndjson"),
        ("golden/nominal.json", "reference/golden/nominal.json"),
        ("convergence.json", "reference/convergence.json"),
        ("provenance.json", "reference/provenance.json"),
    ):
        assert (tmp_path / "recreated" / candidate).read_bytes() == (ROOT / frozen).read_bytes()


@pytest.mark.parametrize("relative_path", ["policy.json", "reference/golden/nominal.json"])
def test_frozen_verifier_rejects_modified_input(tmp_path, relative_path):
    copy = tmp_path / "cdr"
    shutil.copytree(ROOT, copy)
    target = copy / relative_path
    target.write_bytes(target.read_bytes() + b" ")
    with pytest.raises(ValueError, match="hash"):
        verify_frozen(copy)


def test_bridge_intent_freezes_all_five_cross_domain_links():
    intent = json.loads((ROOT / "bridge_intent.json").read_text())
    links = {(item["direction"], item["source"], item["target"]) for item in intent["links"]}
    assert links == {
        ("d2a", "stimulus_bit", "data_voltage"),
        ("a2d", "data_voltage", "sliced_bit"),
        ("d2a", "up", "up_voltage"),
        ("d2a", "dn", "dn_voltage"),
        ("a2d", "clock_voltage", "recovered_clock"),
    }
    assert verify_frozen(ROOT)["input_hashes"]["bridge_intent.json"]


def test_regeneration_requires_recorded_python_version(monkeypatch):
    assert can_regenerate_frozen(ROOT) is (platform.python_version() == json.loads((ROOT / "reference/provenance.json").read_text())["python_version"])
    monkeypatch.setattr(platform, "python_version", lambda: "0.0")
    assert can_regenerate_frozen(ROOT) is False


def test_preserved_original_reference_is_intact_and_controls_are_unchanged(tmp_path):
    old = tmp_path / "old"
    with tarfile.open(ROOT / "reference/history/phase-clamping-v1.tar.gz") as archive:
        archive.extractall(old, filter="data")
    provenance = verify_frozen(old)
    assert provenance["data_hashes"]["golden/nominal.json"] == "160daf34a761519a59b9896321e0cf6e881348fd9734abbc813cb6ea54022e7d"
    for name in ("scenario.json", "policy.json", "project.json", "bridge_intent.json",
                 "bridges.json", "testbench.cir", "stimulus.json", "stimulus.ndjson", "measure.py",
                 *(f"source/{name}.vams" for name in
                   ("cdr_top", "prbs", "alexander_pd", "charge_pump", "loop_filter", "vco"))):
        assert (old/name).read_bytes() == (ROOT/name).read_bytes()
    from amsforge.verification.reference import load_reference
    assert load_reference(old).provenance["generated_before_dut_cdr"] is True
