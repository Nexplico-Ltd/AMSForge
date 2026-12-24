# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Requirement evaluation and result construction."""
import platform

import amsforge

from .errors import CheckError
from .measure import (
    band_check, edge_time, gain, peak_to_peak, time_weighted_mean, window_slice)
from .run import RunInput
from .spec import Requirement, Spec

TRACE_UNITS = "trace units"


def _judge(value: float, requirement: Requirement) -> tuple[str, float]:
    margins = []
    if requirement.min is not None:
        margins.append(value - requirement.min)
    if requirement.max is not None:
        margins.append(requirement.max - value)
    margin = min(margins)
    return ("pass" if margin >= 0 else "fail"), margin


def _measure(requirement: Requirement, run: RunInput, references: dict) -> dict:
    trace = run.trace
    window = window_slice(trace.times, requirement.window.start, requirement.window.stop)
    times = trace.times[window]
    kind = requirement.kind
    if kind == "gain":
        outputs = trace.signal(requirement.output)[window]
        inputs = trace.signal(requirement.input)[window]
        value = gain(times, outputs, inputs, basis=requirement.basis, unit=requirement.unit)
        status, margin = _judge(value, requirement)
        return dict(status=status, measured=value, unit=requirement.unit, margin=margin,
                    limit={"min": requirement.min, "max": requirement.max},
                    details={"basis": requirement.basis, "points": len(times)})
    values = trace.signal(requirement.signal)[window]
    if kind in ("rise_time", "fall_time"):
        edge = edge_time(times, values, rising=kind == "rise_time", levels=requirement.levels,
                         thresholds=requirement.thresholds, min_edge_points=requirement.min_edge_points)
        status, margin = _judge(edge.duration, requirement)
        return dict(status=status, measured=edge.duration, unit="s", margin=margin,
                    limit={"min": requirement.min, "max": requirement.max},
                    details={"start_time": edge.start_time, "end_time": edge.end_time, "points": edge.points})
    if kind == "waveform_band":
        if requirement.reference_path not in references:
            raise CheckError("CHK-REF-INVALID", f"reference {requirement.reference_path} was not loaded")
        ref_times, ref_values = references[requirement.reference_path]
        band = band_check(times, values, ref_times, ref_values, requirement.band_abs, requirement.band_rel)
        return dict(status="pass" if band.violations == 0 else "fail", measured=None,
                    unit=TRACE_UNITS, margin=band.min_margin,
                    limit={"abs": requirement.band_abs, "rel": requirement.band_rel},
                    details={"evaluated": band.evaluated, "violations": band.violations,
                             "worst_time": band.worst_time, "worst_value": band.worst_value,
                             "worst_reference": band.worst_reference})
    value = {"final_value": lambda: time_weighted_mean(times, values), "min_value": lambda: min(values),
             "max_value": lambda: max(values)}[kind]()
    status, margin = _judge(value, requirement)
    return dict(status=status, measured=value, unit=TRACE_UNITS, margin=margin,
                limit={"min": requirement.min, "max": requirement.max}, details={"points": len(times)})


def evaluate_requirement(requirement: Requirement, run: RunInput, references: dict) -> dict:
    entry = {"id": requirement.id, "kind": requirement.kind}
    try:
        entry.update(_measure(requirement, run, references))
        entry["diagnostics"] = []
    except CheckError as exc:
        entry.update(status="error", measured=None, unit=None, limit=None, margin=None, details={},
                     diagnostics=[{"code": exc.code, "message": exc.message}])
    return entry


def evaluate_spec(spec: Spec, run: RunInput, references: dict) -> list[dict]:
    return [evaluate_requirement(r, run, references) for r in spec.requirements]


def build_result(*, spec_path: str, spec_sha256: str, run_dir: str, run: RunInput, requirements: list[dict]) -> dict:
    statuses = {entry["status"] for entry in requirements}
    status = "error" if "error" in statuses else "fail" if "fail" in statuses else "pass"
    return {
        "schema_version": "1.0",
        "status": status,
        "spec": {"path": spec_path, "sha256": spec_sha256},
        "run": {"path": run_dir, "manifest_sha256": run.manifest_sha256, "trace_sha256": run.trace_sha256,
                "trace_binding": run.trace_binding, "source_sha256": run.manifest["source_sha256"],
                "testbench_sha256": run.manifest["testbench_sha256"]},
        "tool": {"amsforge_version": amsforge.__version__, "python_version": platform.python_version()},
        "requirements": requirements,
    }
