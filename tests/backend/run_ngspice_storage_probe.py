#!/usr/bin/env python3
# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Measure native save mode isolation and pause behavior in ngspice."""
import argparse
import ctypes
import hashlib
import json
import math
import os
import resource
import subprocess
import sys
import tempfile
import tracemalloc
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from amsforge.backends.ngspice.cosim_adapter import NgspiceAnalogAdapter
from amsforge.backends.ngspice.cosim_config import NgspiceCosimConfig


class NativeVectorInfo(ctypes.Structure):
    _fields_ = [
        ("name", ctypes.c_char_p), ("kind", ctypes.c_int), ("flags", ctypes.c_short),
        ("realdata", ctypes.POINTER(ctypes.c_double)), ("complexdata", ctypes.c_void_p),
        ("length", ctypes.c_int),
    ]


def _native_vector(adapter, name):
    function = adapter._library._library.ngGet_Vec_Info
    function.argtypes = [ctypes.c_char_p]
    function.restype = ctypes.POINTER(NativeVectorInfo)
    info = function(name.encode("ascii"))
    if not info:
        raise RuntimeError(f"ngGet_Vec_Info({name!r}) returned NULL")
    vector = info.contents
    if not vector.realdata:
        raise RuntimeError(f"ngGet_Vec_Info({name!r}) has no real data")
    return [float(vector.realdata[index]) for index in range(vector.length)]


def _native_length(adapter):
    return len(_native_vector(adapter, "time"))


def _deck(folder, index, save_none):
    path = folder / f"analysis-{index}.cir"
    save = ".save none\n" if save_none else ".save v(out)\n"
    path.write_text(
        "Storage lifecycle probe\nV1 in 0 1\nR1 in out 1k\nC1 out 0 1n\n"
        ".options method=trap\n" + save + ".tran 1e-8 4e-5 0 1e-8\n.end\n",
        encoding="utf-8",
    )
    return path


def _sequence(library_path, modes):
    """Run circuit loads in one process, closing each adapter between loads."""
    rows = []
    adapters = []
    with tempfile.TemporaryDirectory(prefix="amsforge-ngspice-storage-") as temp:
        folder = Path(temp)
        for index, mode in enumerate(modes):
            adapter = NgspiceAnalogAdapter(
                _deck(folder, index, mode == "save-none"),
                NgspiceCosimConfig((), (), Fraction(1, 10**8), 30., Path(library_path)),
            )
            adapters.append(adapter)
            adapter.initialize((), ())
            stops = (10, 20, 30) if mode == "save-none" else (10,)
            for stop_us in stops:
                arrival = adapter.advance(Fraction(stop_us, 10**6))
                rows.append({
                    "analysis": mode,
                    "requested_seconds": float(Fraction(stop_us, 10**6)),
                    "observed_seconds": float(arrival.time),
                    "callback_count": len(adapter.sample_history),
                    "native_vector_length": _native_length(adapter),
                    "rss_bytes": int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024),
                    "python_traced_bytes": int(tracemalloc.get_traced_memory()[0]),
                })
                if index == len(modes) - 1 and stop_us == stops[-1]:
                    rows[-1]["native_time_values"] = _native_vector(adapter, "time")
                    rows[-1]["native_out_values"] = _native_vector(adapter, "v(out)")
            adapter.close()
    return rows


def _valid_observations(rows, modes):
    expected = [(mode, stop / 1e6) for mode in modes
                for stop in ((10, 20, 30) if mode == "save-none" else (10,))]
    if not isinstance(rows, list) or len(rows) != len(expected) or not rows:
        return False
    for row, (mode, requested) in zip(rows, expected, strict=True):
        if not isinstance(row, dict) or row.get("analysis") != mode:
            return False
        for name in ("requested_seconds", "observed_seconds"):
            value = row.get(name)
            if type(value) not in (int, float) or not math.isfinite(value):
                return False
        if row["requested_seconds"] != requested:
            return False
        for name in ("callback_count", "native_vector_length", "rss_bytes", "python_traced_bytes"):
            value = row.get(name)
            if type(value) is not int or value < 0:
                return False
        if row["native_vector_length"] == 0:
            return False
    for name in ("native_time_values", "native_out_values"):
        values = rows[-1].get(name)
        if not isinstance(values, list) or len(values) != rows[-1]["native_vector_length"]:
            return False
        if any(type(value) not in (int, float) or not math.isfinite(value) for value in values):
            return False
    return True


def _run_sequence(script: Path, library_path: str, modes: tuple[str, ...]) -> dict[str, object]:
    def text_output(value):
        return value.decode("utf-8", errors="replace") if isinstance(value, bytes) else value or ""

    try:
        process = subprocess.run(
            [sys.executable, "-B", str(script), "--sequence", library_path, ",".join(modes)],
            text=True, capture_output=True, check=False, timeout=90,
        )
    except subprocess.TimeoutExpired as exc:
        return {"status": "timeout", "returncode": None, "stdout": text_output(exc.stdout),
                "stderr": text_output(exc.stderr), "observations": []}
    result = {"status": "nonzero_exit", "returncode": process.returncode,
              "stdout": process.stdout, "stderr": process.stderr, "observations": []}
    if process.returncode:
        return result
    result["status"] = "invalid_output"
    try:
        rows = json.loads(process.stdout)
    except (ValueError, TypeError):
        return result
    if _valid_observations(rows, modes):
        result.update(status="passed", observations=rows)
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output", nargs="?")
    parser.add_argument("--physical", action="store_true")
    parser.add_argument("--stock")
    parser.add_argument("--candidate")
    parser.add_argument("--sequence", nargs=2, metavar=("LIBRARY", "MODES"))
    args = parser.parse_args()
    if args.sequence:
        tracemalloc.start()
        modes = tuple(args.sequence[1].split(","))
        print(json.dumps(_sequence(args.sequence[0], modes), sort_keys=True))
        return
    if args.physical:
        if not args.output or not args.candidate:
            parser.error("output and --candidate are required for physical acceptance")
        from tests.backend.run_sampled_voltage import run
        rc=run(streamed=True,library_path=args.candidate)
        ordinary=_sequence(args.candidate,("history",))
        baseline=_run_sequence(Path(__file__).resolve(),args.candidate,("history",))
        fresh=baseline["observations"]
        matches=(baseline["status"]=="passed" and len(ordinary)==len(fresh)==1
                 and ordinary[0]["native_vector_length"]>1
                 and ordinary[0]["native_time_values"]==fresh[0]["native_time_values"]
                 and ordinary[0]["native_out_values"]==fresh[0]["native_out_values"])
        report={"streamed_rc":rc,"ordinary_after_streamed":ordinary,
                "fresh_process_baseline":baseline,
                "ordinary_after_streamed_matches_baseline":matches}
        Path(args.output).write_text(json.dumps(report,sort_keys=True,indent=2)+"\n")
        if not matches:raise SystemExit(1)
        return
    if not args.output or not args.stock or not args.candidate:
        parser.error("output, --stock, and --candidate are required")
    tracemalloc.start()
    script = Path(__file__).resolve()
    stock_result = _run_sequence(script, args.stock, ("history", "save-none", "history"))
    candidate_results = [
        _run_sequence(script, args.candidate, ("history", "save-none", "history")),
        _run_sequence(script, args.candidate, ("save-none", "history")),
        _run_sequence(script, args.candidate, ("history",)),
    ]
    stock = stock_result["observations"]
    candidate, reverse, baseline = [result["observations"] for result in candidate_results]
    candidate_path = Path(args.candidate).resolve()
    candidate_hash = hashlib.sha256(candidate_path.read_bytes()).hexdigest()
    stock_hash = hashlib.sha256(Path(args.stock).resolve().read_bytes()).hexdigest()
    manifest_path = Path(str(candidate_path) + ".storage.json")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    source_lock = json.loads((Path(__file__).resolve().parents[2] / "docker/ngspice/source.json")
                             .read_text(encoding="utf-8"))
    report = {
        "stock_library": str(Path(args.stock).resolve()), "stock_library_sha256": stock_hash,
        "candidate_library": str(candidate_path), "candidate_library_sha256": candidate_hash,
        "candidate_manifest": manifest,
        "stock_result": stock_result, "candidate_results": candidate_results,
        "candidate_manifest_matches": manifest.get("schema_version") == 1
          and manifest.get("capability") == source_lock["capability"]
          and manifest.get("upstream_revision") == source_lock["upstream_revision"]
          and manifest.get("source_archive_sha256") == source_lock["source_archive_sha256"]
          and manifest.get("patch_sha256") == source_lock["patch_sha256"]
          and manifest.get("library_sha256") == candidate_hash,
        "stock_observations": stock, "candidate_observations": candidate,
        "reverse_order_observations": reverse, "fresh_process_baseline": baseline,
        "candidate_history_matches_baseline": len(candidate) == 5 and len(baseline) == 1
          and candidate[4].get("native_time_values") == baseline[0].get("native_time_values")
          and candidate[4].get("native_out_values") == baseline[0].get("native_out_values"),
        "stock_leaks_save_none": stock_result["status"] == "passed" and len(stock) == 5 and stock[4]["native_vector_length"] == 1,
        "candidate_isolates_analyses": len(candidate) == 5
          and candidate[1]["native_vector_length"] == 1
          and candidate[4]["native_vector_length"] > 1,
        "candidate_reverse_order_recovers_history": len(reverse) == 4
          and reverse[3]["native_vector_length"] > 1,
        "candidate_pause_storage_bounded": len(candidate) == 5
          and candidate[1]["native_vector_length"] == candidate[2]["native_vector_length"]
          == candidate[3]["native_vector_length"] == 1,
        "candidate_pause_callbacks_increase": len(candidate) == 5
          and candidate[1]["callback_count"] < candidate[2]["callback_count"]
          < candidate[3]["callback_count"],
        "callback_times_match_requests": all(
            row["requested_seconds"] == row["observed_seconds"]
            for row in stock + candidate + reverse
        ),
        "tracemalloc_active": True,
    }
    required = ("candidate_manifest_matches", "candidate_isolates_analyses",
                "candidate_reverse_order_recovers_history", "candidate_pause_storage_bounded",
                "candidate_pause_callbacks_increase", "candidate_history_matches_baseline",
                "callback_times_match_requests")
    report["candidate_lifecycle_passed"] = (
        all(result["status"] == "passed" for result in candidate_results)
        and all(report[name] for name in required)
    )
    Path(args.output).write_text(json.dumps(report, sort_keys=True, indent=2) + "\n")
    if not report["candidate_lifecycle_passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
