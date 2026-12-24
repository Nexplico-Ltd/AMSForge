# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Independently audit scheduled trials; never qualify incomplete cells."""

import argparse
import hashlib
import json
import math
from statistics import median
from pathlib import Path

from .native_cosim_config import comparison_schedule, validate_config


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':')).encode()


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate JSON key: ' + key)
        result[key] = value
    return result


def _reject_constant(value):
    raise ValueError('non-finite JSON number: ' + value)


def _load_json(data):
    return json.loads(data, object_pairs_hook=_unique_pairs,
                      parse_constant=_reject_constant)


def _valid_metrics(result):
    wall = result.get('wall_seconds')
    rss = result.get('peak_rss_bytes')
    return (
        type(wall) in (int, float)
        and math.isfinite(wall)
        and wall > 0
        and type(rss) is int
        and rss > 0
    )



def _valid_process(result, *, required):
    process = result.get('process')
    if process is None:
        return not required
    return (type(process) is dict and type(process.get('exit_code')) is int
            and process['exit_code'] == 0 and process.get('timed_out') is False
            and process.get('cancelled') is False and process.get('cleanup_verified') is True
            and process.get('descendant_failure') is False)


def audit(frozen: Path, artifacts: Path) -> dict:
    record = _load_json(Path(frozen).read_bytes())
    if record.get('schema_version') != '1.0':
        raise ValueError('unsupported frozen comparison format')
    config = record['config']
    validate_config(config)
    if record.get('canonical_config_sha256') != hashlib.sha256(_canonical(config)).hexdigest():
        raise ValueError('frozen config identity mismatch')
    if record.get('matrix_scope') != 'partial-rc-only' or record.get('full_matrix_qualified') is not False:
        raise ValueError('frozen matrix scope was changed')
    expected = comparison_schedule(config)
    if record.get('schedule') != expected or record.get('schedule_sha256') != hashlib.sha256(
            _canonical(expected)).hexdigest():
        raise ValueError('frozen schedule identity mismatch')
    root = Path(artifacts)
    observed_path = root / 'trials.jsonl'
    observations = []
    if observed_path.exists():
        for line in observed_path.read_text().splitlines():
            if line.strip():
                observations.append(_load_json(line))
    if (root / 'protocol-deviation.json').exists():
        return _quarantine_report(config, expected, observations, root)
    if 'execution' in config:
        from .native_cosim_execution import verify_inventory
        verify_inventory(config['execution']['files'])
        if config['execution'].get('cases'):
            from .native_cosim_config import validate_execution_cases
            validate_execution_cases(config['execution'])
    by_key = {}
    for item in observations:
        if (type(item) is not dict or type(item.get('warmup')) is not bool
                or any(type(item.get(field)) is not int or item[field] < 0
                       for field in ('scenario_index', 'repeat'))
                or any(type(item.get(field)) is not str
                       for field in ('launcher', 'workload', 'arm'))):
            raise ValueError('invalid trial identity field type')
        key = tuple(item.get(field) for field in (
            'launcher', 'workload', 'scenario_index', 'arm', 'warmup', 'repeat')) + (item.get('boundary', 'worker') if 'boundaries' in config else 'worker',)
        if key in by_key:
            raise ValueError('duplicate trial observation')
        by_key[key] = item
    required = []
    incomplete = []
    for trial_index, entry in enumerate(expected):
        key = tuple(entry[field] for field in (
            'launcher', 'workload', 'scenario_index', 'arm', 'warmup', 'repeat')) + (entry.get('boundary', 'worker'),)
        required.append(key)
        result = by_key.get(key)
        if result is None or result.get('status') != 'success':
            incomplete.append(dict(entry, reason='missing' if result is None else result.get('status')))
            continue
        expected_engine = {'P': 'python', 'H': 'rust-hybrid', 'N': 'rust-native'}[entry['arm']]
        retained_valid = ('execution' not in config or _retained_trial_valid(
            root, trial_index, result, config['execution']))
        scientific_identity_valid = (
            retained_valid
            and result.get('boundary') == entry.get('boundary', 'worker')
            and result.get('mode', 'ordinary') == 'ordinary'
            and result.get('event_engine') == expected_engine
            and result.get('scientific_equal') is True
            and _valid_metrics(result)
            and _valid_process(result, required='execution' in config)
            and all(
                isinstance(config.get(field), str)
                and len(config[field]) == 64
                and result.get(field) == config[field]
                for field in ('codec_sha256', 'source_sha256')
            )
        )
        if not scientific_identity_valid:
            incomplete.append(dict(entry, reason='invalid_scientific_evidence'))
    if set(by_key) - set(required):
        raise ValueError('unexpected trial outside frozen schedule')
    for entry in expected:
        key = tuple(entry[field] for field in ('launcher', 'workload', 'scenario_index', 'arm', 'warmup', 'repeat')) + (entry.get('boundary', 'worker'),)
        result = by_key.get(key)
        reference_key = key[:3] + ('P',) + key[4:]
        reference = by_key.get(reference_key)
        if result and reference and 'scientific_files' in result:
            if result['scientific_files'] != reference.get('scientific_files'):
                incomplete.append(dict(entry, reason='scientific_output_mismatch'))
    missing_trials = sum(item['reason'] == 'missing' for item in incomplete)
    failed_trials = sum(item['reason'] not in ('missing', 'invalid_scientific_evidence', 'scientific_output_mismatch')
                        for item in incomplete)
    invalid_scientific_trials = sum(
        item['reason'] in ('invalid_scientific_evidence', 'scientific_output_mismatch') for item in incomplete)
    cells = _performance_cells(config, by_key, incomplete)
    # A complete schedule alone is not a scientific or performance qualification.
    return {
        'schema_version': '1.0',
        'performance_cells': cells,
        'rc_performance_passed': all(cell['passed'] for cell in cells),
        'scheduled_trials': len(expected),
        'observed_trials': len(observations),
        'missing_trials': missing_trials,
        'failed_trials': failed_trials,
        'invalid_scientific_trials': invalid_scientific_trials,
        'incomplete_cells': incomplete,
        'performance_accepted': False,
        'matrix_scope': 'partial-rc-only',
        'full_matrix_qualified': False,
        'qualification_state': ('blocked' if incomplete else
                                'partial_matrix' if 'execution' in config else
                                'pending_semantic_and_resource_audit'),
    }



def _quarantine_report(config, expected, observations, root):
    """Retain a protocol violation without promoting any timing distribution."""
    raw = (root / 'protocol-deviation.json').read_bytes()
    deviation = _load_json(raw)
    if (type(deviation) is not dict or deviation.get('schema_version') != '1.0'
            or deviation.get('status') != 'invalid-protocol'
            or type(deviation.get('reason')) is not str or not deviation['reason']):
        raise ValueError('invalid protocol deviation record')
    fields = ('launcher', 'workload', 'scenario_index', 'arm', 'warmup', 'repeat')
    if 'boundaries' in config:
        fields += ('boundary',)
    def key(row):
        if type(row) is not dict or any(field not in row for field in fields):
            raise ValueError('invalid trial identity in quarantined experiment')
        return _canonical({field: row[field] for field in fields})
    by_key = {}
    for row in observations:
        identity = key(row)
        if identity in by_key:
            raise ValueError('duplicate trial observation')
        by_key[identity] = row
    required = {key(row) for row in expected}
    if set(by_key) - required:
        raise ValueError('unexpected trial outside frozen schedule')
    incomplete = [dict(row, reason='protocol_deviation' if key(row) in by_key else 'missing')
                  for row in expected]
    return dict(schema_version='1.0', matrix_scope='partial-rc-only', full_matrix_qualified=False,
                qualification_state='invalid-protocol', performance_accepted=False,
                rc_performance_passed=False, performance_cells=_performance_cells(config, {}, incomplete),
                scheduled_trials=len(expected), observed_trials=len(observations),
                missing_trials=len(required - set(by_key)),
                failed_trials=sum(row.get('status') != 'success' for row in observations),
                invalid_scientific_trials=0, unverified_scientific_trials=len(observations),
                semantics_revalidated=False, incomplete_cells=incomplete,
                protocol_deviation=deviation, protocol_deviation_sha256=hashlib.sha256(raw).hexdigest())


def _retained_trial_valid(root, index, result, execution):
    """Re-read raw observations and rerun the independent RC scientific oracle."""
    from amsforge.performance.model import Scenario
    from .native_cosim_execution import SCIENTIFIC_FILES, file_digest
    from .workloads import check_semantics

    directory = root / f'trial-{index:04d}'
    try:
        if result.get('trial_directory') != directory.name:
            return False
        if _load_json((directory / 'trial.json').read_bytes()) != result:
            return False
        scenario = Scenario(**execution['cases'][result['workload']]['scenario'])
        simulation = directory / 'simulation'
        if check_semantics(scenario, simulation) != result.get('semantics'):
            return False
        names = list(SCIENTIFIC_FILES)
        if scenario.probes:
            names.append('probe-observations.ndjson.gz')
        actual = {name: file_digest(simulation / name) for name in names}
        return actual == result.get('scientific_files')
    except (OSError, ValueError, KeyError, TypeError):
        return False


def _performance_cells(config, observations, incomplete):
    """Report provisional per-cell budgets without qualifying the partial matrix."""
    cells = []
    for launcher in config['launchers']:
        for boundary in config.get('boundaries', ['worker']):
            for row in config['rc_matrix']:
                workload = f'rc-{row[0]}-{row[1]}-{row[2]}'
                def matches(item):
                    return (item['launcher'] == launcher and item['workload'] == workload
                            and item.get('boundary', 'worker') == boundary)
                complete = not any(matches(item) for item in incomplete)
                cell = dict(launcher=launcher, boundary=boundary, workload=workload,
                            complete=complete, passed=False, native_python_wall_ratio=None,
                            wall_ratio_limit=(config['dense_worker_ratio_limit']
                                              if boundary == 'worker' and row[1] == 1000
                                              else config['wall_ratio_limit']),
                            rss_passed=None, wall_passed=None)
                if complete:
                    samples = [item for item in observations.values()
                               if matches(item) and item['warmup'] is False]
                    medians = {arm: {metric: median(item[metric] for item in samples if item['arm'] == arm)
                                     for metric in ('wall_seconds', 'peak_rss_bytes')}
                               for arm in ('P', 'H', 'N')}
                    ratio = medians['N']['wall_seconds'] / medians['P']['wall_seconds']
                    allowance = max(config['rss_fraction_limit'] * medians['P']['peak_rss_bytes'],
                                    config['rss_absolute_allowance_bytes'])
                    cell.update(medians=medians, native_python_wall_ratio=ratio,
                                wall_passed=ratio <= cell['wall_ratio_limit'],
                                rss_limit_bytes=medians['P']['peak_rss_bytes'] + allowance,
                                rss_passed=medians['N']['peak_rss_bytes'] <= medians['P']['peak_rss_bytes'] + allowance)
                    cell['passed'] = cell['wall_passed'] and cell['rss_passed']
                cells.append(cell)
    return cells


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--frozen', required=True, type=Path)
    parser.add_argument('--artifacts', required=True, type=Path)
    args = parser.parse_args(argv)
    print(json.dumps(audit(args.frozen, args.artifacts), sort_keys=True, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
