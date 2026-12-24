# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Frozen M8.2 gate arithmetic and validation of the boundary measurement."""
import pytest

from scripts.performance import m82_boundary_analysis as analysis


def report(loop=1000, event_runtime=0, other=0, halt_resume=0, solver=0, callback=0, advances=10):
    cats = {'event_runtime': event_runtime, 'other': other, 'halt_resume': halt_resume,
            'solver': solver, 'callback': callback}
    counts = {'other': advances, 'event_runtime': 1}
    return {'loop_ns': loop, 'categories': {k: {'ns': v, 'count': counts.get(k, 1)}
                                            for k, v in cats.items()}}


def test_threshold_is_frozen():
    assert analysis.GATE_THRESHOLD == 0.30
    assert analysis.GATE_WORKLOAD == 'm82-rc-feedback'


def test_shares_sum_to_one_with_event_runtime_and_solver():
    r = report(event_runtime=300, other=50, halt_resume=100, solver=450, callback=100)
    s = analysis.shares(r)
    assert s['lower'] == pytest.approx(0.2)
    assert s['upper'] == pytest.approx(0.25)
    assert s['lower'] + s['event_runtime'] + s['solver'] + 0.05 == pytest.approx(1.0)


def test_verdict_proceed_at_exactly_threshold():
    assert analysis.verdict([report(halt_resume=200, callback=100, solver=700)]) == 'PROCEED'


def test_verdict_no_go_when_upper_below_threshold():
    r = report(halt_resume=100, callback=100, other=50, solver=750)
    assert analysis.verdict([r, r, r]) == 'NO_GO'


def test_verdict_inconclusive_when_bounds_straddle():
    r = report(halt_resume=150, callback=100, other=100, solver=650)
    assert analysis.verdict([r]) == 'INCONCLUSIVE'


def test_verdict_uses_median_across_trials():
    low = report(halt_resume=100, solver=900)
    high = report(halt_resume=500, solver=500)
    assert analysis.verdict([low, low, high]) == 'NO_GO'
    assert analysis.verdict([low, high, high]) == 'PROCEED'


def test_zero_loop_time_is_unavailable():
    with pytest.raises(ValueError, match='unavailable'):
        analysis.shares(report(loop=0))
    with pytest.raises(ValueError, match='unavailable'):
        analysis.shares(report(advances=0))


def test_overhead_check_rejects_shift_beyond_spread():
    off = [10.0, 10.1, 9.9, 10.05, 9.95]
    assert analysis.overhead_check(off, [10.0, 10.1, 9.9, 10.02, 9.98])['accepted']
    assert not analysis.overhead_check(off, [11.0, 11.1, 10.9, 11.05, 10.95])['accepted']


def test_overhead_check_requires_five_samples():
    with pytest.raises(ValueError, match='at least 5'):
        analysis.overhead_check([1.0] * 4, [1.0] * 5)


def test_slope_exact_line():
    fit = analysis.slope([(10, 25.0), (20, 45.0), (40, 85.0)])
    assert fit['slope'] == pytest.approx(2.0)
    assert fit['intercept'] == pytest.approx(5.0)


def test_slope_needs_three_distinct_x():
    with pytest.raises(ValueError, match='three distinct'):
        analysis.slope([(1, 1.0), (1, 2.0), (2, 3.0)])


def test_quartiles_inclusive():
    q = analysis.quartiles([1.0, 2.0, 3.0, 4.0, 5.0])
    assert q == {'min': 1.0, 'q1': 2.0, 'median': 3.0, 'q3': 4.0, 'max': 5.0}
