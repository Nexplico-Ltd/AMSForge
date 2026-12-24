# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Validate before aggregating; retain failures and measurement provenance."""
from collections import Counter
from dataclasses import asdict
from pathlib import Path
import statistics

from .codec import decode_trial, encode_trial, require


def simulation_size(run: Path) -> int:
    total = 0
    for path in run.rglob('*'):
        require(not path.is_symlink() and (path.is_file() or path.is_dir()), 'simulation artifact type')
        if path.is_file():
            total += path.stat().st_size
    return total


def summarize(trials: tuple) -> dict[str, object]:
    require(bool(trials), 'no trial records')
    buckets = {}
    identifiers = set()
    for trial in trials:
        decode_trial(encode_trial(trial))
        require(trial.id not in identifiers, 'duplicate trial identity')
        identifiers.add(trial.id)
        key = (trial.scenario_id, trial.mode, trial.provenance.get('environment_id', 'unavailable'),
               trial.provenance.get('launcher', 'unavailable'))
        buckets.setdefault(key, []).append(trial)
    groups, passed = [], all(t.status == 'success' for t in trials)
    for key, rows in sorted(buckets.items()):
        successful = [t for t in rows if not t.warmup and t.status == 'success']
        required = rows[0].provenance.get('required_repetitions', 1) if key[1] == 'ordinary' else 1
        require(type(required) is int and required > 0, 'required repetitions')
        if len(successful) != required:
            passed = False
        metrics = {}
        for name in sorted({name for row in rows for name in row.metrics}):
            present = [row.metrics[name] for row in rows if name in row.metrics and not row.warmup]
            labels = {(m.unit, m.method, m.scope) for m in present}
            require(len(labels) <= 1, 'inconsistent metric definition')
            values = [t.metrics[name].value for t in successful if name in t.metrics and t.metrics[name].value is not None]
            stats = None
            if values:
                q1, _, q3 = statistics.quantiles(values, n=4, method='inclusive') if len(values) > 1 else [values[0]]*3
                stats = dict(count=len(values), samples=values, minimum=min(values), maximum=max(values),
                             median=statistics.median(values), q1=q1, q3=q3)
            metrics[name] = {'distribution': stats, 'availability_counts': dict(Counter(m.availability for m in present)),
                             'definition': dict(zip(('unit', 'method', 'scope'), next(iter(labels)))) if labels else None,
                             'limitations': sorted({m.reason for m in present if m.reason})}
        groups.append(dict(scenario_id=key[0], mode=key[1], environment_id=key[2], launcher=key[3],
                           successful_samples=len(successful), required_samples=required, metrics=metrics))
    return {'schema_version': '1.0', 'status': 'success' if passed else 'failed',
            'quantile_method': 'statistics.quantiles inclusive', 'groups': groups,
            'trials': [asdict(t) for t in trials],
            'pure_solver_time': {'availability': 'unavailable', 'reason': 'Native calls include Python callbacks and other native work.'}}


def render_markdown(summary: dict[str, object]) -> str:
    lines = ['# AMSForge performance baseline', '', f"Status: {summary['status']}", '',
             '| Scenario | Mode | Launcher | Samples | Wall median (s) |', '| --- | --- | --- | --- | --- |']
    for group in summary['groups']:
        metric = group['metrics'].get('wall_seconds', {}).get('distribution')
        median = format(metric['median'], '.6g') if metric else 'unavailable'
        lines.append(f"| {group['scenario_id']} | {group['mode']} | {group['launcher']} | {group['successful_samples']}/{group['required_samples']} | {median} |")
    lines += ['', 'Ordinary, instrumented and profiled trials are separate. Warmups are excluded.',
              'Native inclusive time is not pure solver time. Cross-process or cross-thread timers may overlap.',
              'Uncovered wall time remains unattributed; no solver-time residual is inferred.',
              'CPU and context switches may miss short-lived processes. RSS is a sampled concurrent sum, not unique memory.',
              'The JSON report retains every trial, raw samples, availability and provenance.', '']
    return '\n'.join(lines)
