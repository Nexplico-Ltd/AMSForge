# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Approved, immutable policy for native mixed-worker comparisons."""

RC_MATRIX = (
    (4000000, 10000, 1),
    (4000000, 1000, 1),
    (4000000, 100000, 1),
    (4000000, 10000, 0),
    (4000000, 10000, 16),
    (4000000, 1000, 16),
    (8000000, 10000, 1),
)
ORDERS = ('PHN', 'HNP', 'NPH', 'NHP', 'PNH')
ARMS = ('P', 'H', 'N')
LAUNCHERS = ('docker', 'podman')
WALL_LIMIT = 1.05
DENSE_WORKER_LIMIT = 0.80
RSS_FRACTION = 0.05
RSS_ALLOWANCE = 4 * 1024 * 1024


def trial_schedule(workload: str, scenario_index: int) -> list[dict]:
    """Record the complete rotation before executing any timed trials."""
    if not workload or not isinstance(scenario_index, int) or scenario_index < 0:
        raise ValueError('invalid workload or scenario index')
    result = [
        dict(workload=workload, scenario_index=scenario_index,
             arm=arm, warmup=True, repeat=0)
        for arm in ARMS
    ]
    for repeat in range(5):
        for arm in ORDERS[(repeat + scenario_index) % len(ORDERS)]:
            result.append(dict(workload=workload, scenario_index=scenario_index,
                               arm=arm, warmup=False, repeat=repeat + 1))
    return result


def validate_config(config: dict) -> None:
    """Reject policy tuning, missing workloads and ambiguous trial layouts."""
    if not isinstance(config, dict) or config.get('schema_version') != '1.0':
        raise ValueError('invalid native comparison config schema')
    if config.get('arms') != list(ARMS):
        raise ValueError('comparison arm identities changed')
    launchers = config.get('launchers')
    if not isinstance(launchers, list) or not launchers or len(set(launchers)) != len(launchers) \
            or any(item not in LAUNCHERS for item in launchers):
        raise ValueError('invalid comparison launchers')
    if 'boundaries' in config and config['boundaries'] != ['worker', 'cli']:
        raise ValueError('comparison requires separate worker and CLI boundaries')
    matrix = config.get('rc_matrix')
    if matrix != [list(row) for row in RC_MATRIX]:
        raise ValueError('RC matrix differs from approved policy')
    expected = {
        'warmups': 1, 'ordinary_trials': 5,
        'wall_ratio_limit': WALL_LIMIT,
        'dense_worker_ratio_limit': DENSE_WORKER_LIMIT,
        'rss_fraction_limit': RSS_FRACTION,
        'rss_absolute_allowance_bytes': RSS_ALLOWANCE,
    }
    for key, value in expected.items():
        if type(config.get(key)) is not type(value) or config[key] != value:
            raise ValueError('comparison policy changed: ' + key)


def comparison_schedule(config: dict) -> list[dict]:
    """Keep historical worker-only freezes readable; new boundaries are explicit."""
    result = []
    for launcher in config['launchers']:
        for boundary in config.get('boundaries', ['worker']):
            for index, row in enumerate(config['rc_matrix']):
                workload = f'rc-{row[0]}-{row[1]}-{row[2]}'
                for trial in trial_schedule(workload, index):
                    entry = dict(launcher=launcher, **trial)
                    if 'boundaries' in config:
                        entry['boundary'] = boundary
                    result.append(entry)
    return result


def validate_execution_cases(execution: dict) -> None:
    """Prevent a short fixture from being timed under an approved workload label."""
    expected = {f'rc-{horizon}-{delay}-{probes}': dict(
        id=f'rc-{horizon}-{delay}-{probes}', family='mixed', horizon=horizon, delay=delay, probes=probes)
                for horizon, delay, probes in RC_MATRIX}
    cases = execution.get('cases')
    if not isinstance(cases, dict) or set(cases) != set(expected):
        raise ValueError('execution scenario inventory differs from approved RC matrix')
    for name, scenario in expected.items():
        if cases[name].get('scenario') != scenario or any(
                type(cases[name]['scenario'].get(field)) is not int
                for field in ('horizon', 'delay', 'probes')):
            raise ValueError('execution scenario differs from approved RC matrix: ' + name)
