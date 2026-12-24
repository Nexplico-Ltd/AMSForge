# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Measure the ngspice/event-runtime boundary share of the native worker loop (M8.2 step 0).

Each scenario alternates diagnostics-off and diagnostics-on trials. A diagnostics
trial without a worker report is a failed trial, never a zero measurement.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import time

from amsforge.performance.model import Scenario

from . import m82_boundary_analysis as analysis
from .provenance import collect_provenance
from .workloads import check_semantics, materialize, prepare_probes, simulation_argv

REPORT_ENV = 'AMSFORGE_BOUNDARY_TIMING_FILE'
TRIAL_TIMEOUT_SECONDS = 300

SCENARIOS = (
    Scenario(analysis.GATE_WORKLOAD, 'mixed', 4000000, 10000, 1),
    Scenario('m82-rc-delay-1000', 'mixed', 4000000, 1000, 1),
    Scenario('m82-rc-delay-100000', 'mixed', 4000000, 100000, 1),
    Scenario('m82-rc-horizon-2000000', 'mixed', 2000000, 10000, 1),
)


def prepare_inputs(scenario: Scenario, destination: Path) -> Path:
    """Materialize fixed inputs outside any timed region."""
    Path(destination).parent.mkdir(parents=True, exist_ok=True)
    materialize(scenario, destination)
    prepare_probes(scenario, destination)
    return destination


def run_trial(scenario: Scenario, diagnostics: bool, workdir: Path, inputs: Path | None = None) -> dict:
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    inputs = inputs if inputs is not None else prepare_inputs(scenario, workdir / 'inputs')
    result, report_path = workdir / 'result', workdir / 'boundary-report.json'
    env = {k: v for k, v in os.environ.items() if k != REPORT_ENV}
    if diagnostics:
        env[REPORT_ENV] = str(report_path)
    argv = [sys.executable, '-m', 'amsforge', *simulation_argv(scenario, inputs, result),
            '--cosim-backend', 'rust-native']
    row = {'scenario': scenario.id, 'diagnostics': diagnostics, 'status': 'failed',
           'wall_seconds': None, 'report': None, 'detail': None}
    began = time.monotonic()
    try:
        done = subprocess.run(argv, env=env, capture_output=True, timeout=TRIAL_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        row['detail'] = 'timeout'
        return row
    wall = time.monotonic() - began
    if done.returncode != 0:
        row['detail'] = f'exit {done.returncode}: {done.stderr[-400:].decode(errors="replace")}'
        return row
    report = None
    if diagnostics:
        if not report_path.is_file():
            row['detail'] = 'diagnostics run produced no boundary report'
            return row
        report = json.loads(report_path.read_text())
    try:
        check_semantics(scenario, result)
    except Exception as error:  # semantic evidence failure invalidates the sample
        row['detail'] = f'semantic check failed: {error}'
        return row
    row.update(status='completed', wall_seconds=wall, report=report)
    return row


def _identity() -> dict:
    library = os.environ.get('AMSFORGE_NGSPICE_SHARED_LIBRARY')
    digest = hashlib.sha256(Path(library).read_bytes()).hexdigest() if library and Path(library).is_file() else None
    keys = ('AMSFORGE_TOOLS', 'AMSFORGE_NGSPICE_SHARED_LIBRARY', 'AMSFORGE_NATIVE_COSIM_WORKER',
            'AMSFORGE_RUNTIME_PROFILE', 'AMSFORGE_BASE_IMAGE', 'AMSFORGE_BASE_IMAGE_DIGEST')
    return {**{k: os.environ.get(k) for k in keys}, 'ngspice_library_sha256': digest}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--artifacts', type=Path, required=True)
    parser.add_argument('--repeats', type=int, default=5)
    args = parser.parse_args(argv)
    output = args.artifacts / 'm82-boundary.json'
    if output.exists():
        raise FileExistsError(output)
    if args.repeats < analysis.MIN_SAMPLES:
        parser.error(f'--repeats must be at least {analysis.MIN_SAMPLES}')
    args.artifacts.mkdir(parents=True, exist_ok=True)
    scenarios, failures, loop_points = {}, [], []
    provenance_inputs = None
    for scenario in SCENARIOS:
        root = args.artifacts / scenario.id
        inputs = prepare_inputs(scenario, root / 'inputs')
        provenance_inputs = provenance_inputs or inputs
        run_trial(scenario, False, root / 'warmup', inputs=inputs)
        trials = []
        for index in range(args.repeats):
            for diagnostics in (False, True):
                trials.append(run_trial(scenario, diagnostics, root / f'{index}-{"on" if diagnostics else "off"}', inputs=inputs))
        failures += [t for t in trials if t['status'] != 'completed']
        off = [t['wall_seconds'] for t in trials if not t['diagnostics'] and t['status'] == 'completed']
        on = [t['wall_seconds'] for t in trials if t['diagnostics'] and t['status'] == 'completed']
        reports = [t['report'] for t in trials if t['report'] is not None]
        entry = {'trials': trials, 'wall_off': off, 'wall_on': on}
        if len(off) >= analysis.MIN_SAMPLES and len(on) >= analysis.MIN_SAMPLES and reports:
            entry['overhead'] = analysis.overhead_check(off, on)
            entry['shares'] = [analysis.shares(r) for r in reports]
            entry['loop_ns'] = analysis.quartiles([r['loop_ns'] for r in reports])
            entry['advance_calls'] = statistics.median(r['categories']['other']['count'] for r in reports)
            entry['event_runtime_share'] = analysis.quartiles([s['event_runtime'] for s in entry['shares']])
            entry['lower_share'] = analysis.quartiles([s['lower'] for s in entry['shares']])
            entry['upper_share'] = analysis.quartiles([s['upper'] for s in entry['shares']])
            entry['end_to_end_boundary_share'] = analysis.quartiles(
                [(r['categories']['halt_resume']['ns'] + r['categories']['callback']['ns']) / (w * 1e9)
                 for r, w in zip(reports, on)])
            loop_points.append((entry['advance_calls'], entry['loop_ns']['median']))
        scenarios[scenario.id] = entry
    record = {'schema_version': '1.0', 'gate_threshold': analysis.GATE_THRESHOLD,
              'gate_workload': analysis.GATE_WORKLOAD, 'repeats': args.repeats,
              'identity': _identity(), 'provenance': collect_provenance(provenance_inputs),
              'scenarios': scenarios, 'failures': failures}
    gate = scenarios.get(analysis.GATE_WORKLOAD, {})
    if 'shares' in gate and not failures:
        record['verdict'] = analysis.verdict([t['report'] for t in gate['trials'] if t['report'] is not None])
        record['overhead_accepted'] = all(s.get('overhead', {}).get('accepted') for s in scenarios.values())
        record['per_advance_cost_ns'] = analysis.slope(loop_points)
    else:
        record['verdict'] = 'INVALID'
    with output.open('x', encoding='utf-8') as stream:
        json.dump(record, stream, sort_keys=True, indent=2, default=str)
        stream.write('\n')
    print(f"verdict={record['verdict']} failures={len(failures)} -> {output}")
    return 1 if failures or record['verdict'] == 'INVALID' else 0


if __name__ == '__main__':
    raise SystemExit(main())
