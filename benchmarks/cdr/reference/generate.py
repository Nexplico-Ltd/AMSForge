# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Generate independent CDR candidates in a new directory only."""
import argparse
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import platform

from benchmarks.cdr.measure import measure_cdr
from benchmarks.cdr.reference.loop import simulate_reference
from benchmarks.cdr.reference.prbs import load_scenario, prbs_events


ROOT = Path(__file__).parents[1]


def _json(value) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def _time(value: Fraction) -> dict:
    return {"numerator": value.numerator, "denominator": value.denominator}


def _hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_ndjson(path: Path, records: list[dict]) -> None:
    path.write_bytes(b"".join(_json(row) for row in records))


def _source_hashes(scenario_path: Path, policy_path: Path, root: Path = ROOT) -> dict:
    paths = {"scenario.json": scenario_path, "policy.json": policy_path,
             "project.json": root / "project.json", "bridge_intent.json": root / "bridge_intent.json",
             "measure.py": root / "measure.py"}
    for path in sorted((root / "source").glob("*.vams")):
        paths[f"source/{path.name}"] = path
    for path in sorted((root / "reference").glob("*.py")):
        paths[f"reference/{path.name}"] = path
    return {name: _hash(path) for name, path in paths.items()}


def _source_tree_hash(source_hashes: dict) -> str:
    return hashlib.sha256(_json({k: v for k, v in source_hashes.items() if k.startswith("source/")})).hexdigest()


def _comparison(first, second) -> dict:
    a, b = first["measurements"], second["measurements"]
    clocks_a = [(r["time"], r["value"]) for r in first["events"] if r["signal"] == "recovered_clock"]
    clocks_b = [(r["time"], r["value"]) for r in second["events"] if r["signal"] == "recovered_clock"]
    if len(clocks_a) != len(clocks_b) or any(x[1] != y[1] for x, y in zip(clocks_a, clocks_b)):
        edge_error = None
        unmatched = abs(len(clocks_a) - len(clocks_b)) or 1
    else:
        edge_error = max((abs(float(Fraction(**x[0]) - Fraction(**y[0]))) for x, y in zip(clocks_a, clocks_b)), default=0.0)
        unmatched = 0
    control_a = a["control"]["trajectory_volts"]
    control_b = b["control"]["trajectory_volts"]
    if len(control_a) != len(control_b):
        raise ValueError("reference observation grids differ")
    acquisition = (abs(a["acquisition_seconds"] - b["acquisition_seconds"])
                   if a["acquisition_seconds"] is not None and b["acquisition_seconds"] is not None else None)
    return {"acquisition": acquisition,
            "frequency": abs(a["steady_state_frequency_error_ppm"] - b["steady_state_frequency_error_ppm"]),
            "phase": max(abs(a["phase_error"][name] - b["phase_error"][name]) for name in ("peak_seconds", "bias_seconds")),
            "control": max((abs(x - y) for x, y in zip(control_a, control_b)), default=0.0),
            "activity": {"pulses": max(abs(a["activity"][name] - b["activity"][name]) for name in ("up_pulses", "dn_pulses")),
                         "seconds": max(abs(a["activity"][name] - b["activity"][name]) for name in ("up_high_seconds", "dn_high_seconds"))},
            "recovered_data": {"bit_errors": abs(a["recovered_data"]["bit_errors"] - b["recovered_data"]["bit_errors"]),
                               "compared_bits": abs(a["recovered_data"]["compared_bits"] - b["recovered_data"]["compared_bits"])},
            "clock_edge_seconds": edge_error, "unmatched_clock_edges": unmatched}


def _within_budget(difference: dict, policy: dict) -> bool:
    budget = policy["comparison"]
    return (difference["acquisition"] is not None and difference["acquisition"] <= budget["acquisition_seconds"]
            and difference["frequency"] <= budget["steady_state_frequency_ppm"]
            and difference["phase"] <= budget["phase_peak_seconds"]
            and difference["control"] <= budget["control_volts"]["absolute"]
            and difference["activity"]["pulses"] <= budget["activity_pulses_per_window"]
            and difference["activity"]["seconds"] <= budget["activity_seconds_per_window"]
            and difference["recovered_data"]["bit_errors"] == 0
            and difference["recovered_data"]["compared_bits"] == 0
            and difference["unmatched_clock_edges"] == 0
            and difference["clock_edge_seconds"] is not None
            and difference["clock_edge_seconds"] <= budget["phase_peak_seconds"])


def generate(output: Path, scenario_path: Path, policy_path: Path, *,
             generation_context: str = "initial_before_dut") -> dict:
    if generation_context not in ("initial_before_dut", "approved_reference_repair"):
        raise ValueError("invalid generation context")
    output = Path(output)
    if output.exists():
        raise FileExistsError(output)
    scenario_path, policy_path = Path(scenario_path), Path(policy_path)
    scenario = load_scenario(scenario_path)
    policy = json.loads(policy_path.read_text())
    hashes = _source_hashes(scenario_path, policy_path)
    expected = policy.get("expected_source_sha256")
    if expected is not None and expected != _source_tree_hash(hashes):
        raise ValueError("source hash does not match pinned policy")
    steps = [Fraction(**policy["solver"]["reference_nominal_step_seconds"])]
    steps += [Fraction(**item) for item in policy["solver"]["reference_refinement_steps_seconds"]]
    if len(steps) != 3 or not steps[0] > steps[1] > steps[2] > 0:
        raise ValueError("invalid reference refinement steps")
    output.mkdir(parents=True)
    stimulus = [{"time": _time(bit.time), "index": bit.index, "value": bit.value, "voltage": bit.voltage}
                for bit in prbs_events(scenario)]
    _write_ndjson(output / "stimulus.ndjson", stimulus)
    (output / "stimulus.json").write_bytes(_json({"schema_version": "1.0", "bits": stimulus}))

    runs = {}
    for name, step in zip(("nominal", "refined-1", "refined-2"), steps):
        folder = output / name
        folder.mkdir()
        run = simulate_reference(scenario, step)
        events = [{"time": _time(event.time), "signal": event.signal, "value": event.value} for event in run.events]
        waveforms = [{"time": _time(sample.time), "control": sample.control, "phase": sample.phase}
                     for sample in run.observations]
        _write_ndjson(folder / "events.ndjson", events)
        _write_ndjson(folder / "waveforms.ndjson", waveforms)
        measured = measure_cdr(folder / "events.ndjson", folder / "waveforms.ndjson", output / "stimulus.ndjson", policy)
        (folder / "measurements.json").write_bytes(_json(measured))
        runs[name] = {"events": events, "waveforms": waveforms, "measurements": measured}

    differences = {"nominal_to_refined_1": _comparison(runs["nominal"], runs["refined-1"]),
                   "refined_1_to_refined_2": _comparison(runs["refined-1"], runs["refined-2"])}
    gate = (all(run["measurements"]["locked"] and run["measurements"]["recovered_data"]["bit_errors"] == 0
                for run in runs.values())
            and all(_within_budget(value, policy) for value in differences.values()))
    convergence = {"schema_version": "1.0", **differences, "gate_passed": gate}
    (output / "convergence.json").write_bytes(_json(convergence))
    golden = {"schema_version": "1.0", "stimulus_sha256": _hash(output / "stimulus.json"),
              **runs["nominal"]}
    (output / "golden").mkdir()
    (output / "golden/nominal.json").write_bytes(_json(golden))
    data_hashes = {name: _hash(output / name) for name in
                   ("stimulus.json", "stimulus.ndjson", "golden/nominal.json", "convergence.json")}
    envelope = {
        "acquisition_seconds": max(1e-9, *(value["acquisition"] or 0 for value in differences.values())),
        "frequency_ppm": max(0.1, *(value["frequency"] for value in differences.values())),
        "phase_seconds": max(2e-14, *(value["phase"] for value in differences.values())),
        "clock_edge_seconds": max(2e-14, *(value["clock_edge_seconds"] or 0 for value in differences.values())),
        "control_volts": max(1e-7, *(value["control"] for value in differences.values())),
        "activity_pulses": max(1, *(value["activity"]["pulses"] for value in differences.values())),
        "activity_seconds": max(1e-12, *(value["activity"]["seconds"] for value in differences.values())),
    }
    provenance = {"schema_version": "1.0", "kind": "independent_python_equations_no_dut_traces",
                  "python_version": platform.python_version(), "input_hashes": hashes,
                  "source_tree_sha256": _source_tree_hash(hashes),
                  "run_steps_seconds": [_time(step) for step in steps], "data_hashes": data_hashes,
                  "uncertainty_envelope": envelope,
                  "uncertainty_rationale": "Conservative floors exceed observed step differences; acquisition has one-window reporting resolution of 128 UI, separate from numerical refinement uncertainty.",
                  "generated_before_dut_cdr": generation_context == "initial_before_dut",
                  "generation_context": generation_context,
                  "generated_before_qualification": True}
    (output / "provenance.json").write_bytes(_json(provenance))
    return {"gate_passed": gate, "convergence": convergence, "provenance": provenance}


def verify_frozen(root: Path) -> dict:
    root = Path(root)
    provenance = json.loads((root / "reference/provenance.json").read_text())
    policy = json.loads((root / "policy.json").read_text())
    current = _source_hashes(root / "scenario.json", root / "policy.json", root)
    if current != provenance.get("input_hashes"):
        raise ValueError("frozen input hash mismatch")
    if _source_tree_hash(current) != provenance.get("source_tree_sha256") or policy.get("expected_source_sha256") != provenance.get("source_tree_sha256"):
        raise ValueError("frozen source hash mismatch")
    locations = {"stimulus.json": root / "stimulus.json",
                 "stimulus.ndjson": root / "stimulus.ndjson",
                 "golden/nominal.json": root / "reference/golden/nominal.json",
                 "convergence.json": root / "reference/convergence.json"}
    if {name: _hash(path) for name, path in locations.items()} != provenance.get("data_hashes"):
        raise ValueError("frozen data hash mismatch")
    golden = json.loads(locations["golden/nominal.json"].read_text())
    convergence = json.loads(locations["convergence.json"].read_text())
    if golden.get("stimulus_sha256") != _hash(locations["stimulus.json"]) or not convergence.get("gate_passed") or not golden.get("measurements", {}).get("locked"):
        raise ValueError("frozen golden hash or reference gate mismatch")
    envelope = provenance["uncertainty_envelope"]
    mapping = {"acquisition_seconds": "acquisition_seconds",
               "steady_state_frequency_ppm": "frequency_ppm",
               "phase_peak_seconds": "phase_seconds",
               "activity_seconds_per_window": "activity_seconds",
               "activity_pulses_per_window": "activity_pulses"}
    for budget_name, envelope_name in mapping.items():
        budget = policy["comparison"][budget_name]
        if budget < 10 * envelope[envelope_name] or budget > policy["engineering_limits"][budget_name]:
            raise ValueError("frozen policy budget outside uncertainty/engineering limits")
    control = policy["comparison"]["control_volts"]["absolute"]
    if control < 10 * envelope["control_volts"] or control > policy["engineering_limits"]["control_volts"]:
        raise ValueError("frozen control budget outside uncertainty/engineering limits")
    if policy["comparison"]["phase_peak_seconds"] < 10 * envelope["clock_edge_seconds"] or policy["comparison"]["recovered_bit_errors"] != 0:
        raise ValueError("frozen clock/bit budget invalid")
    return provenance


def can_regenerate_frozen(root: Path) -> bool:
    return verify_frozen(root)["python_version"] == platform.python_version()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--scenario", type=Path, default=ROOT / "scenario.json")
    parser.add_argument("--policy", type=Path, default=ROOT / "policy.json")
    parser.add_argument("--generation-context", choices=("initial_before_dut", "approved_reference_repair"),
                        default="initial_before_dut")
    args = parser.parse_args()
    result = generate(args.output, args.scenario, args.policy,
                      generation_context=args.generation_context)
    if not result["gate_passed"]:
        raise SystemExit("Independent CDR baseline gate failed; inspect the candidate directory")
