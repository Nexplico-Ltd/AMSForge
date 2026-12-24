# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Frozen M8.2 gate arithmetic and validation of the boundary measurement.

The threshold is fixed here, in a commit that precedes every measurement.
"""
import statistics

GATE_THRESHOLD = 0.30
GATE_WORKLOAD = 'm82-rc-feedback'
MIN_SAMPLES = 5


def shares(report: dict) -> dict:
    """Return each category's share of loop time; raise when the report is unusable."""
    loop = report['loop_ns']
    cats = report['categories']
    if loop <= 0 or cats['other']['count'] == 0:
        raise ValueError('boundary shares unavailable: no loop time or no advance calls')
    ns = {name: cats[name]['ns'] / loop for name in cats}
    lower = ns['halt_resume'] + ns['callback']
    return {'lower': lower, 'upper': lower + ns['other'],
            'event_runtime': ns['event_runtime'], 'solver': ns['solver']}


def verdict(reports: list[dict]) -> str:
    """PROCEED, NO_GO, or INCONCLUSIVE (the lower and upper bounds straddle the gate)."""
    computed = [shares(r) for r in reports]
    lower = statistics.median(s['lower'] for s in computed)
    upper = statistics.median(s['upper'] for s in computed)
    if lower >= GATE_THRESHOLD:
        return 'PROCEED'
    if upper < GATE_THRESHOLD:
        return 'NO_GO'
    return 'INCONCLUSIVE'


def quartiles(values: list[float]) -> dict:
    q1, median, q3 = statistics.quantiles(values, n=4, method='inclusive')
    return {'min': min(values), 'q1': q1, 'median': median, 'q3': q3, 'max': max(values)}


def overhead_check(off_wall: list[float], on_wall: list[float]) -> dict:
    """Accept diagnostics only if the median shift stays within the off arm's spread."""
    if len(off_wall) < MIN_SAMPLES or len(on_wall) < MIN_SAMPLES:
        raise ValueError(f'overhead check needs at least {MIN_SAMPLES} samples per arm')
    off = quartiles(off_wall)
    tolerance = max(off['q3'] - off['q1'], 0.01 * off['median'])
    difference = statistics.median(on_wall) - off['median']
    return {'accepted': abs(difference) <= tolerance, 'median_off': off['median'],
            'median_on': statistics.median(on_wall), 'difference': difference,
            'tolerance': tolerance}


def slope(points: list[tuple[int, float]]) -> dict:
    """Least-squares line through (event count, loop time) points."""
    if len({x for x, _ in points}) < 3:
        raise ValueError('slope fit needs three distinct x values')
    mean_x = statistics.fmean(x for x, _ in points)
    mean_y = statistics.fmean(y for _, y in points)
    sxx = sum((x - mean_x) ** 2 for x, _ in points)
    sxy = sum((x - mean_x) * (y - mean_y) for x, y in points)
    return {'slope': sxy / sxx, 'intercept': mean_y - sxy / sxx * mean_x}
