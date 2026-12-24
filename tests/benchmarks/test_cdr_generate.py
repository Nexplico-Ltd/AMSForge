# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import hashlib
import json
from pathlib import Path

import pytest

from benchmarks.cdr.reference.generate import generate


ROOT = Path(__file__).parents[2] / "benchmarks/cdr"


def _inputs(tmp_path):
    scenario = json.loads((ROOT / "scenario.json").read_text())
    scenario["timing"]["horizon_seconds"] = {"numerator": 32, "denominator": 10**9}
    scenario["loop"]["initial_frequency_hz"] = 1e9
    scenario["loop"]["initial_phase_cycles"] = 0.5
    policy = json.loads((ROOT / "policy.json").read_text())
    policy["timing"]["horizon_seconds"] = {"numerator": 32, "denominator": 10**9}
    policy["timing"]["window_bits"] = 8
    policy["timing"]["steady_state_windows"] = 2
    policy["timing"]["acquisition_persistence_windows"] = 2
    policy["timing"]["minimum_postlock_bits"] = 8
    scenario_path, policy_path = tmp_path / "scenario.json", tmp_path / "policy.json"
    scenario_path.write_text(json.dumps(scenario, sort_keys=True) + "\n")
    policy_path.write_text(json.dumps(policy, sort_keys=True) + "\n")
    return scenario_path, policy_path


def test_candidate_generation_is_reproducible_and_records_refinement(tmp_path):
    scenario, policy = _inputs(tmp_path)
    first, second = tmp_path / "first", tmp_path / "second"
    a = generate(first, scenario, policy)
    b = generate(second, scenario, policy)
    assert a["gate_passed"] is True
    assert b["gate_passed"] is True
    assert (first / "golden/nominal.json").read_bytes() == (second / "golden/nominal.json").read_bytes()
    assert (first / "convergence.json").read_bytes() == (second / "convergence.json").read_bytes()
    assert (first / "provenance.json").read_bytes() == (second / "provenance.json").read_bytes()
    provenance = json.loads((first / "provenance.json").read_text())
    assert provenance["input_hashes"]["scenario.json"] == hashlib.sha256(scenario.read_bytes()).hexdigest()
    assert provenance["input_hashes"]["policy.json"] == hashlib.sha256(policy.read_bytes()).hexdigest()
    assert len(provenance["run_steps_seconds"]) == 3
    assert len(set(map(str, provenance["run_steps_seconds"]))) == 3
    convergence = json.loads((first / "convergence.json").read_text())
    for family in ("acquisition", "frequency", "phase", "control", "activity", "recovered_data"):
        assert family in convergence["nominal_to_refined_1"]


def test_existing_candidate_directory_is_untouched(tmp_path):
    scenario, policy = _inputs(tmp_path)
    output = tmp_path / "existing"
    output.mkdir()
    sentinel = output / "keep.txt"
    sentinel.write_text("do not replace")
    with pytest.raises(FileExistsError):
        generate(output, scenario, policy)
    assert list(output.iterdir()) == [sentinel]
    assert sentinel.read_text() == "do not replace"


def test_approved_reference_repair_records_actual_generation_context(tmp_path):
    scenario, policy = _inputs(tmp_path)
    report = generate(tmp_path / "repair", scenario, policy,
                      generation_context="approved_reference_repair")
    assert report["gate_passed"] is True
    provenance = report["provenance"]
    assert provenance["generated_before_dut_cdr"] is False
    assert provenance["generated_before_qualification"] is True
    assert provenance["generation_context"] == "approved_reference_repair"


def test_unknown_generation_context_does_not_create_candidate(tmp_path):
    scenario, policy = _inputs(tmp_path)
    output = tmp_path / "unknown"
    with pytest.raises(ValueError, match="generation context"):
        generate(output, scenario, policy, generation_context="unknown")
    assert not output.exists()


def test_missing_input_and_stale_source_pin_fail(tmp_path):
    scenario, policy = _inputs(tmp_path)
    with pytest.raises(FileNotFoundError):
        generate(tmp_path / "missing", scenario, tmp_path / "absent.json")
    pinned = json.loads(policy.read_text())
    pinned["expected_source_sha256"] = "0" * 64
    policy.write_text(json.dumps(pinned) + "\n")
    with pytest.raises(ValueError, match="source hash"):
        generate(tmp_path / "stale", scenario, policy)
