# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Compare complete M7.2 matrices without pooling launchers or diagnostic modes."""
import argparse
from dataclasses import asdict
import hashlib
import os
from pathlib import Path
import sys
import tempfile

from amsforge.performance.codec import decode_trial, dumps, loads, parse_config, require
from amsforge.performance.report import summarize

_TIMING_BOUNDARY = 'CLI launch to exit; excludes inputs, plan preparation and postchecks'

_FIXED_ENV = ('python', 'dependencies', 'os', 'machine', 'cpu_model', 'cpu_affinity',
              'resource_limits', 'threads', 'clock_ticks_per_second', 'memory_page_bytes',
              'executable', 'package_path', 'launcher')
_IDENTITY = ('revision', 'dirty', 'image_identity', 'environment_id', 'tracked_changes_sha256', 'benchmark_sources')
_METRICS = {'wall_seconds': ('seconds', 'monotonic launch-to-exit', 'CLI process tree'),
            'sampled_tree_rss_bytes': ('bytes', 'linux-procfs-sampling', 'CLI process tree')}


def _digest(path):
    require(path.is_file() and not path.is_symlink(), f'regular file required: {path}')
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _read(root, *, frozen_config: Path | None = None):
    config = parse_config((root/'resolved-config.json').read_bytes())
    frozen = parse_config((Path(frozen_config) if frozen_config is not None else Path(__file__).with_name('baseline.json')).read_bytes())
    require(config == frozen, 'frozen baseline configuration')
    environment = loads((root/'environment.json').read_bytes())
    require(type(environment) is dict, 'environment')
    for name in (*_FIXED_ENV, *_IDENTITY):
        require(name in environment, f'environment missing {name}')
    require(type(environment['benchmark_sources']) is dict and bool(environment['benchmark_sources']), 'benchmark source hash map')
    require(environment['dirty'] is False and environment['launcher'] in ('docker', 'podman'), 'clean pinned launcher')
    require(type(environment['revision']) is str and len(environment['revision']) == 40, 'recorded revision')
    summary = loads((root/'summary.json').read_bytes())
    require(type(summary) is dict and type(summary.get('trials')) is list, 'summary trials')
    expected = {(s.id, mode, n, warmup) for s in config.scenarios
                for mode, n, warmup in ([('ordinary', 0, True)] + [('ordinary', n, False) for n in range(config.repetitions)]
                                       + [('instrumented', 0, False), ('profiled', 0, False)])}
    rows, seen, ids, inputs, native = [], set(), set(), {}, {}
    logical_inputs, selection_paths = {}, {}
    scenarios = {s.id: s for s in config.scenarios}
    for embedded in summary['trials']:
        row = decode_trial(dumps({'schema_version': '1.0', **embedded}))
        key = (row.scenario_id, row.mode, row.repetition, row.warmup)
        require(key in expected and key not in seen and row.id not in ids, 'unique scheduled trial')
        seen.add(key); ids.add(row.id)
        original = root/'trials'/row.id/'trial.json'
        require(original.is_file() and not original.is_symlink(), 'original trial file')
        actual = decode_trial(original.read_bytes())
        require(actual == row and row.status == 'success' and row.exit_code == 0, 'successful original trial')
        for name in (*_FIXED_ENV, *_IDENTITY):
            require(name in row.provenance and row.provenance[name] == environment[name], f'trial provenance {name}')
        scenario = scenarios[row.scenario_id]
        for name, value in dict(required_repetitions=config.repetitions, sample_interval_seconds=.01,
                simulation_horizon_ticks=scenario.horizon, source_delay_ticks=scenario.delay,
                selected_scalar_probes=scenario.probes,
                additional_voltage_probes=int(scenario.family == 'mixed' and scenario.probes > 0)).items():
            require(type(row.provenance.get(name)) is type(value) and row.provenance[name] == value, f'scenario provenance {name}')
        require(row.provenance.get('timing_boundary') == _TIMING_BOUNDARY, 'fixed timing boundary')
        for name, labels in _METRICS.items():
            metric = row.metrics.get(name)
            require(metric is not None and (metric.unit, metric.method, metric.scope) == labels, f'metric definition {name}')
            require(metric.value is not None and metric.value > 0, f'required metric {name}')
        captured = row.provenance.get('inputs')
        require(type(captured) is dict and bool(captured), 'captured workload inputs')
        directory = root/'inputs'/row.scenario_id
        require(not directory.is_symlink(), 'input directory')
        require(set(p.name for p in directory.iterdir()) == set(captured), 'input inventory')
        for name, digest in captured.items():
            require(Path(name).name == name and name not in ('.', '..'), 'input filename')
            require(_digest(directory/name) == digest, f'input digest {name}')
        require(inputs.setdefault(row.scenario_id, captured) == captured, 'stable workload inputs')
        logical = dict(captured)
        paths = []
        if 'plan.json' in captured:
            from amsforge.probes.codec import read_probe_artifact
            content = (directory/'plan.json').read_bytes()
            validation = read_probe_artifact(content, artifact_kind='result')
            require(validation.status == 'valid', 'valid saved probe plan')
            plan = loads(content)
            descriptor = loads((root/'trials'/row.id/'descriptor.json').read_bytes())
            saved_inputs = descriptor.get('inputs')
            require(type(saved_inputs) is str and Path(saved_inputs).is_absolute(), 'saved input coordinate')
            for i, probe in enumerate(plan['probe_plan']['probes']):
                for j, selection in enumerate(probe['selection_sources']):
                    location = selection.get('source_location')
                    if location is None:
                        continue
                    require(location['path'] == str(Path(saved_inputs)/'probes.json'), 'recorded selection path')
                    paths.append(dict(pointer=f'/probe_plan/probes/{i}/selection_sources/{j}/source_location/path', original=location['path']))
                    location['path'] = 'probes.json'
            logical['plan.json'] = hashlib.sha256(dumps(plan)).hexdigest()
        require(logical_inputs.setdefault(row.scenario_id, logical) == logical, 'stable logical inputs')
        require(selection_paths.setdefault(row.scenario_id, paths) == paths, 'stable selection paths')
        evidence = row.provenance.get('native_run')
        require(type(evidence) is dict and bool(evidence), 'native identity')
        require(native.setdefault(row.scenario_id, evidence) == evidence, 'stable native identity')
        rows.append(row)
    require(seen == expected, 'complete frozen trial schedule')
    require({p.name for p in (root/'trials').iterdir()} == ids, 'trial inventory')
    recomputed = summarize(tuple(rows))
    require(loads(dumps(recomputed)) == summary and recomputed['status'] == 'success', 'summary matches original trials')
    return dict(summary=recomputed, environment=environment, inputs=inputs, native=native,
                logical_inputs=logical_inputs, selection_paths=selection_paths, configuration=asdict(config), summary_sha256=_digest(root/'summary.json'))


def compare_runs(control: Path, candidate: Path) -> dict:
    before, after = _read(Path(control)), _read(Path(candidate))
    for name in _FIXED_ENV:
        require(before['environment'][name] == after['environment'][name], f'compatible environment {name}')
    # Only this new offline reporter is allowed to differ in benchmark sources.
    def benchmark_sources(data):
        return {k: v for k, v in data['environment']['benchmark_sources'].items() if k != 'scripts/performance/compare.py'}
    require(benchmark_sources(before) == benchmark_sources(after), 'unchanged benchmark sources')
    require(before['logical_inputs'] == after['logical_inputs'], 'identical workload/probe content except recorded selection paths')
    require(before['native'] == after['native'], 'unchanged native/solver evidence')
    scenarios = {}
    for base in before['summary']['groups']:
        if base['mode'] != 'ordinary':
            continue
        other = next(g for g in after['summary']['groups'] if g['scenario_id'] == base['scenario_id'] and g['mode'] == 'ordinary')
        name = base['scenario_id']
        result = {}
        for label, metric_name in (('wall', 'wall_seconds'), ('rss', 'sampled_tree_rss_bytes')):
            b, c = (g['metrics'][metric_name] for g in (base, other))
            bv, cv = b['distribution']['median'], c['distribution']['median']
            threshold = bv*1.05 if label == 'wall' else bv + max(bv*.05, 4*1024*1024)
            target = bv * {'event-probes-16': .90, 'mixed-probes-16': .95}[name] if label == 'wall' and name in ('event-probes-16', 'mixed-probes-16') else None
            result[label] = dict(control=b['distribution'], candidate=c['distribution'], ratio=cv/bv,
                regression_limit=threshold, regression_pass=cv <= threshold, target_limit=target,
                target_pass=None if target is None else cv <= target,
                coverage={'control': b['availability_counts'], 'candidate': c['availability_counts']},
                limitations=sorted(set(b['limitations'] + c['limitations'])))
        result['passed'] = all(m['regression_pass'] and m['target_pass'] is not False for m in result.values())
        scenarios[name] = result
    return dict(schema_version='1.0', status='success' if all(s['passed'] for s in scenarios.values()) else 'failed',
        launcher=before['environment']['launcher'], scenarios=scenarios,
        path_differences={name: {'control': paths, 'candidate': after['selection_paths'][name]}
                          for name, paths in before['selection_paths'].items() if paths != after['selection_paths'][name]},
        formulas=dict(event_target='C <= 0.90 * B', mixed_target='C <= 0.95 * B',
                      wall_regression='C <= 1.05 * B', rss_regression='C <= B + max(0.05 * B, 4194304)'),
        control={k: v for k, v in before.items() if k != 'summary'},
        candidate={k: v for k, v in after.items() if k != 'summary'},
        limitations=['Five ordinary samples describe this workload, not population-wide performance.',
                     'RSS is sampled concurrent process-tree memory, not unique memory or an exact peak.',
                     'This report checks measurement evidence; semantic qualification remains a separate gate.'])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--control', type=Path, required=True)
    parser.add_argument('--candidate', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    temporary = None
    try:
        require(not args.output.exists() and not args.output.is_symlink(), 'new output required')
        report = compare_runs(args.control, args.candidate)
        fd, temporary = tempfile.mkstemp(prefix='.m72-comparison-', dir=args.output.parent)
        with os.fdopen(fd, 'wb') as stream:
            stream.write(dumps(report)); stream.flush(); os.fsync(stream.fileno())
        os.link(temporary, args.output, follow_symlinks=False)
        return 0 if report['status'] == 'success' else 1
    except (ValueError, OSError, KeyError, TypeError, StopIteration) as exc:
        print(f'performance comparison: {exc}', file=sys.stderr)
        return 2
    finally:
        if temporary is not None:
            os.unlink(temporary)


if __name__ == '__main__':
    raise SystemExit(main())
