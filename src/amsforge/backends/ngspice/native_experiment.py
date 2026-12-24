# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Explicit repository experiment with a fail-closed native selection."""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile

from amsforge.bridges.config import parse_bridge_config
from amsforge.frontend.analyzer import analyze_text
from amsforge.ir.build_mixed import build_mixed_ir
from .native_capability import _run_child, validate_capability
from .native_evidence import CapabilityEvidence, ExperimentInputs, parse_capability
from .native_lower import NativeLoweringError, lower_native
from .mixed_compile import render_mixed_backend
from .mixed_simulate import _validate_mixed_deck
from .publish import _publish_new_directory
from .simulate import SimulationError


@dataclass(frozen=True)
class ExperimentResult:
    engine: str
    status: str
    output_dir: str
    source_sha256: str
    bridges_sha256: str
    deck_sha256: str


def input_hashes(inputs: ExperimentInputs) -> dict[str, str]:
    return {f'{name}_sha256': hashlib.sha256(raw).hexdigest() for name, raw in
            (('source', inputs.source_bytes), ('bridges', inputs.bridge_bytes), ('deck', inputs.deck_bytes))}


def _run_external(inputs: ExperimentInputs, capability: CapabilityEvidence, timeout: float) -> ExperimentResult:
    # The ordinary CLI retains its existing semantics. Captured files, rather
    # than original paths that may change, supply this separate reference run.
    with tempfile.TemporaryDirectory(prefix=f'.{inputs.output_dir.name}.experiment-',
                                     dir=inputs.output_dir.parent) as temporary:
        stage = Path(temporary)
        captures = stage / 'inputs'
        captures.mkdir()
        for name, raw in (('source.vams', inputs.source_bytes), ('bridges.json', inputs.bridge_bytes),
                          ('testbench.cir', inputs.deck_bytes)):
            (captures / name).write_bytes(raw)
        run = stage / 'run'
        command = [sys.executable, '-m', 'amsforge', 'simulate', str(captures / 'source.vams'),
            '--bridges', str(captures / 'bridges.json'), '--testbench', str(captures / 'testbench.cir'),
            '--until-tick', str(inputs.until_tick), '--output-dir', str(run)]
        # Pass library selection in child arguments/environment, never mutate
        # the parent environment used by other concurrent experiments.
        environment = dict(os.environ, NGSPICE_SHARED_LIBRARY=str(inputs.library_path.resolve()),
                           AMSFORGE_NGSPICE_SHARED_LIBRARY=str(inputs.library_path.resolve()),
                           OMP_NUM_THREADS='1')
        rc, stdout, stderr = _run_child(command, timeout, env=environment)
        if rc:
            raise RuntimeError(f'external execution failed: {stderr.decode(errors="replace") or stdout.decode(errors="replace")}')
        manifest = json.loads((run / 'manifest.json').read_bytes())
        if manifest.get('status') != 'completed' or manifest.get('ngspice_shared_library_sha256') != capability.identity.library_sha256:
            raise RuntimeError('external run has incomplete or mismatched native evidence')
        hashes = input_hashes(inputs)
        if any(manifest.get(field) != hashes[key] for field, key in (
                ('source_sha256', 'source_sha256'), ('bridges_sha256', 'bridges_sha256'),
                ('testbench_sha256', 'deck_sha256'))):
            raise RuntimeError('external manifest input hashes do not match captured bytes')
        copied = run / 'experiment-inputs'
        copied.mkdir()
        for path in captures.iterdir():
            (copied / path.name).write_bytes(path.read_bytes())
        result = ExperimentResult('external', 'completed', str(inputs.output_dir), **input_hashes(inputs))
        record = {'schema_version': '1.0', **asdict(result),
            'original_paths': {'source': inputs.source_path, 'bridges': inputs.bridge_path, 'deck': inputs.deck_path},
            'until_tick': inputs.until_tick, 'identity': asdict(capability.identity),
            'qualification': 'not established; reference execution only'}
        (run / 'experiment.json').write_text(json.dumps(record, sort_keys=True, allow_nan=False) + '\n')
        validate_capability(capability, inputs.library_path)
        _publish_new_directory(run, inputs.output_dir)
        return result


def run_experiment(inputs: ExperimentInputs, *, engine: str,
                   capability: CapabilityEvidence) -> ExperimentResult:
    if engine not in ('external', 'native'):
        raise ValueError('engine must be external or native')
    if type(inputs.until_tick) is not int or inputs.until_tick < 0:
        raise ValueError('until_tick must be a nonnegative integer')
    if inputs.output_dir.exists() or inputs.output_dir.is_symlink():
        raise FileExistsError(inputs.output_dir)
    if not inputs.output_dir.parent.is_dir():
        raise ValueError('output parent must exist')
    validate_capability(capability, inputs.library_path)
    config = parse_bridge_config(inputs.bridge_bytes.decode('utf-8'), inputs.bridge_path)
    module = build_mixed_ir(analyze_text(inputs.source_bytes.decode('utf-8'), inputs.source_path, mixed=True), config)
    if engine == 'native':
        lower_native(module, config, inputs.deck_bytes, capability)
        raise RuntimeError('native lowering unexpectedly returned unqualified artifacts')
    try:
        _validate_mixed_deck(inputs.deck_bytes, render_mixed_backend(module, config)['model.cir'])
    except SimulationError as exc:
        raise ValueError(f'invalid testbench: {exc}') from exc
    return _run_external(inputs, capability, config.wall_timeout_seconds)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--engine', required=True, choices=('external', 'native'))
    for option in ('source', 'bridges', 'testbench', 'library', 'capability', 'output-dir'):
        parser.add_argument(f'--{option}', required=True, type=Path)
    parser.add_argument('--until-tick', required=True, type=int)
    args = parser.parse_args(argv)
    inputs = None
    try:
        inputs = ExperimentInputs(str(args.source), args.source.read_bytes(), str(args.bridges),
            args.bridges.read_bytes(), str(args.testbench), args.testbench.read_bytes(),
            args.until_tick, args.library, args.output_dir)
        result = run_experiment(inputs, engine=args.engine, capability=parse_capability(args.capability.read_bytes()))
        record, code = {'schema_version': '1.0', **asdict(result)}, 0
    except NativeLoweringError as exc:
        record, code = {'schema_version': '1.0', 'engine': args.engine, 'status': 'rejected',
            'diagnostics': [asdict(diagnostic) for diagnostic in exc.diagnostics],
            **input_hashes(inputs)}, 1
    except (ValueError, OSError) as exc:
        record, code = {'schema_version': '1.0', 'engine': args.engine, 'status': 'invalid', 'message': str(exc)}, 2
    except RuntimeError as exc:
        record, code = {'schema_version': '1.0', 'engine': args.engine, 'status': 'failed', 'message': str(exc)}, 1
    print(json.dumps(record, sort_keys=True, allow_nan=False))
    return code
