# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Run the small M3.2 ngspice-to-DES feedback fixture and publish its traces."""

from dataclasses import dataclass
import argparse
from fractions import Fraction
import ctypes.util
import json
import os
from pathlib import Path
import shutil
import tempfile

from amsforge.backends.ngspice import (
    NgspiceA2DConfig, NgspiceAnalogAdapter, NgspiceCosimConfig,
    NgspiceD2AChannel,
)
from amsforge.frontend.analyzer import analyze_text
from amsforge.ir import build_event_ir
from amsforge.runtime.cosim import CosimCoordinator
from amsforge.runtime.cosim_contracts import A2DBinding, CosimRun, D2ABinding
from amsforge.runtime.physical_time import CosimConfig


ROOT = Path(__file__).parents[2]
DEFAULT_SOURCE = ROOT / "tests/runtime/fixtures/ngspice_rc_feedback.vams"
DEFAULT_DECK = ROOT / "tests/integration/fixtures/ngspice_rc_feedback.cir"
HORIZON = Fraction(4, 1000)
TICK_PERIOD = Fraction(1, 1_000_000_000)
MAX_STEP = Fraction(1, 100_000)
ARTIFACT_NAMES = (
    "synchronization.ndjson", "events.ndjson", "assignments.ndjson", "state.json",
)


def ngspice_library_path() -> Path | None:
    configured = os.environ.get("NGSPICE_SHARED_LIBRARY") or os.environ.get("AMSFORGE_NGSPICE_SHARED_LIBRARY")
    if configured:
        candidate = Path(configured)
        return candidate if candidate.is_file() else None
    known = Path("/foss/tools/ngspice/lib/libngspice.so.0.0.12")
    if known.is_file():
        return known
    located = ctypes.util.find_library("ngspice")
    if located:
        return Path(located)
    return None


@dataclass(frozen=True, slots=True)
class FixtureRunResult:
    run: CosimRun
    horizon: Fraction
    sync_records: tuple[dict, ...]
    event_records: tuple[dict, ...]
    analog_samples: tuple[tuple[Fraction, float], ...]
    state_document: dict


def _records(data: bytes) -> tuple[dict, ...]:
    return tuple(json.loads(line) for line in data.splitlines())


def _state_document(run: CosimRun) -> dict:
    return {
        "final_time": {
            "numerator": run.final_time.numerator,
            "denominator": run.final_time.denominator,
        },
        "state": [[name, value] for name, value in run.state],
    }


def run_ngspice_cosim(
    output_dir: Path,
    *,
    deck: Path = DEFAULT_DECK,
    source: Path = DEFAULT_SOURCE,
    library_path: Path | None = None,
    horizon: Fraction = HORIZON,
    max_step_seconds: Fraction = MAX_STEP,
    wall_timeout_seconds: float = 30.0,
) -> FixtureRunResult:
    """Execute the programmatic bridge fixture, then publish four canonical files."""
    output_dir = Path(output_dir)
    deck, source = Path(deck), Path(source)
    library_path = library_path if library_path is not None else ngspice_library_path()
    try:
        source_text = source.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise ValueError(f"cannot read event fixture {source}: {exc}") from exc
    module = build_event_ir(analyze_text(source_text, str(source)))
    config = NgspiceCosimConfig(
        a2d=(NgspiceA2DConfig("rc-sense", "out", 0.9, 0.04),),
        d2a=(NgspiceD2AChannel("rc-drive", "Vdrive", "voltage"),),
        max_step_seconds=max_step_seconds,
        wall_timeout_seconds=wall_timeout_seconds,
        library_path=library_path,
    )
    adapter = NgspiceAnalogAdapter(deck, config)
    coordinator = CosimCoordinator(
        module, adapter,
        CosimConfig(TICK_PERIOD, horizon),
        a2d=(A2DBinding("rc-sense", "sense", "sense"),),
        d2a=(D2ABinding("rc-drive", "sense", "rc-drive", ((0, 0.0), (1, -1.8))),),
    )
    try:
        run = coordinator.run()
    finally:
        adapter.close()

    observed_name = "v(out)"
    samples = tuple(
        (time_value, vectors[observed_name])
        for time_value, vectors in adapter.sample_history
        if observed_name in vectors
    )
    state = _state_document(run)
    artifacts = {
        "synchronization.ndjson": run.synchronization_ndjson,
        "events.ndjson": run.events_ndjson,
        "assignments.ndjson": run.assignments_ndjson,
        "state.json": (json.dumps(state, sort_keys=True, separators=(",", ":")) + "\n").encode(),
    }
    if output_dir.exists():
        raise FileExistsError(f"artifact destination already exists: {output_dir}")
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{output_dir.name}.", dir=output_dir.parent))
    try:
        for name, content in artifacts.items():
            (staging / name).write_bytes(content)
        os.rename(staging, output_dir)
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise

    return FixtureRunResult(
        run=run,
        horizon=horizon,
        sync_records=_records(run.synchronization_ndjson),
        event_records=_records(run.events_ndjson),
        analog_samples=samples,
        state_document=state,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output_dir", type=Path)
    parser.add_argument("--library", type=Path)
    args = parser.parse_args(argv)
    result = run_ngspice_cosim(args.output_dir, library_path=args.library)
    print(f"ngspice co-simulation completed at {result.run.final_time}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
