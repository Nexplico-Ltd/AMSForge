# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import math

import pytest

from amsforge.spec_check.errors import CheckError
from amsforge.spec_check.measure import (
    band_check, edge_time, gain, peak_to_peak, time_weighted_mean, window_slice)

# A linear 0 -> 1 ramp between t=1 and t=2, flat elsewhere, sampled on an
# exactly representable 0.125 grid so crossings land on exact binary fractions.
TIMES = tuple(i * 0.125 for i in range(0, 25))
RAMP = tuple(min(1.0, max(0.0, t - 1.0)) for t in TIMES)
FALL = tuple(1.0 - v for v in RAMP)


def code_of(call, *args, **kwargs):
    with pytest.raises(CheckError) as info:
        call(*args, **kwargs)
    return info.value.code


def test_rise_time_of_a_linear_ramp_is_eighty_percent_of_its_duration():
    edge = edge_time(TIMES, RAMP, rising=True, levels=(0.0, 1.0), thresholds=(0.1, 0.9), min_edge_points=5)
    assert edge.duration == pytest.approx(0.8, abs=1e-12)
    assert edge.start_time == pytest.approx(1.1, abs=1e-12)
    assert edge.end_time == pytest.approx(1.9, abs=1e-12)
    assert edge.points == 7


def test_auto_levels_use_window_extremes():
    edge = edge_time(TIMES, RAMP, rising=True, levels="auto", thresholds=(0.1, 0.9), min_edge_points=5)
    assert edge.duration == pytest.approx(0.8, abs=1e-12)


def test_custom_thresholds_change_the_duration():
    edge = edge_time(TIMES, RAMP, rising=True, levels=(0.0, 1.0), thresholds=(0.25, 0.75), min_edge_points=5)
    assert edge.duration == 0.5 and edge.start_time == 1.25 and edge.points == 5


def test_fall_time_mirrors_rise_time():
    edge = edge_time(TIMES, FALL, rising=False, levels=(0.0, 1.0), thresholds=(0.1, 0.9), min_edge_points=5)
    assert edge.duration == pytest.approx(0.8, abs=1e-12)
    assert edge.start_time == pytest.approx(1.1, abs=1e-12)


def test_signal_already_above_the_low_threshold_has_no_rising_edge():
    assert code_of(edge_time, (0.0, 1.0, 2.0), (0.5, 1.0, 1.0), rising=True, levels=(0.0, 1.0),
                   thresholds=(0.1, 0.9), min_edge_points=2) == "CHK-NO-CROSSING"


def test_signal_that_never_reaches_the_high_threshold_has_no_edge():
    assert code_of(edge_time, (0.0, 1.0, 2.0), (0.0, 0.3, 0.5), rising=True, levels=(0.0, 1.0),
                   thresholds=(0.1, 0.9), min_edge_points=2) == "CHK-NO-CROSSING"


def test_too_few_points_inside_the_edge_is_an_error_not_a_measurement():
    times = tuple(i * 0.25 for i in range(0, 13))
    values = tuple(min(1.0, max(0.0, t - 1.0)) for t in times)
    kwargs = dict(rising=True, levels=(0.0, 1.0), thresholds=(0.1, 0.9))
    assert code_of(edge_time, times, values, min_edge_points=5, **kwargs) == "CHK-EDGE-POINTS"
    assert edge_time(times, values, min_edge_points=3, **kwargs).points == 3


def test_flat_signal_with_auto_levels_is_an_error():
    assert code_of(edge_time, (0.0, 1.0, 2.0), (1.0, 1.0, 1.0), rising=True, levels="auto",
                   thresholds=(0.1, 0.9), min_edge_points=2) == "CHK-LEVELS"


def test_duplicate_times_at_a_step_do_not_divide_by_zero():
    edge = edge_time((0.0, 1.0, 1.0, 2.0), (0.0, 0.0, 1.0, 1.0), rising=True, levels=(0.0, 1.0),
                     thresholds=(0.1, 0.9), min_edge_points=2)
    assert edge.duration == 0.0 and edge.start_time == 1.0 and edge.points == 2


def test_peak_to_peak_and_time_weighted_mean():
    assert peak_to_peak((1.0, 3.0, -1.0)) == 4.0
    assert time_weighted_mean((0.0, 1.0), (0.0, 2.0)) == 1.0
    assert time_weighted_mean((0.0, 1.0, 3.0), (0.0, 2.0, 2.0)) == pytest.approx((1.0 + 4.0) / 3.0)
    assert code_of(time_weighted_mean, (1.0,), (1.0,)) == "CHK-WINDOW-EMPTY"
    assert code_of(time_weighted_mean, (1.0, 1.0), (1.0, 2.0)) == "CHK-WINDOW-EMPTY"


def test_gain_peak_to_peak_in_ratio_and_decibels():
    times = tuple(float(i) for i in range(8))
    source = (0.0, 1.0, 0.0, -1.0, 0.0, 1.0, 0.0, -1.0)
    out = tuple(2 * v for v in source)
    assert gain(times, out, source, basis="peak_to_peak", unit="V/V") == 2.0
    assert gain(times, out, source, basis="peak_to_peak", unit="dB") == 20 * math.log10(2)


def test_gain_mean_basis_for_dc_steps():
    assert gain((0.0, 1.0, 2.0), (2.0, 2.0, 2.0), (1.0, 1.0, 1.0), basis="mean", unit="V/V") == 2.0


@pytest.mark.parametrize("out,source,basis,unit", [
    ((1.0, 2.0), (1.0, 1.0), "peak_to_peak", "V/V"),
    ((1.0, 2.0), (0.0, 0.0), "mean", "V/V"),
    ((-2.0, -2.0), (1.0, 1.0), "mean", "dB"),
    ((3.0, 3.0), (0.0, 1.0), "peak_to_peak", "dB"),
])
def test_gain_outside_its_domain_is_an_error(out, source, basis, unit):
    assert code_of(gain, (0.0, 1.0), out, source, basis=basis, unit=unit) == "CHK-GAIN-DOMAIN"


def test_gain_with_mismatched_lengths_is_an_error():
    assert code_of(gain, (0.0, 1.0), (1.0, 2.0), (1.0,), basis="mean", unit="V/V") == "CHK-TRACE-INVALID"


def test_window_slice_is_inclusive_and_rejects_empty_windows():
    times = (0.0, 1.0, 2.0, 3.0)
    assert times[window_slice(times, 1.0, 2.0)] == (1.0, 2.0)
    assert code_of(window_slice, times, 1.2, 1.8) == "CHK-WINDOW-EMPTY"
    assert code_of(window_slice, times, 5.0, 6.0) == "CHK-WINDOW-EMPTY"


def test_band_boundary_equality_passes_and_reports_zero_margin():
    result = band_check((0.0, 1.0, 2.0), (1.25, 1.25, 1.25), (0.0, 2.0), (1.0, 1.0), 0.25, 0.0)
    assert (result.evaluated, result.violations, result.min_margin) == (3, 0, 0.0)


def test_band_violation_reports_the_worst_point():
    result = band_check((0.0, 1.0, 2.0), (1.0, 1.5, 1.125), (0.0, 2.0), (1.0, 1.0), 0.25, 0.0)
    assert result.violations == 1 and result.min_margin == -0.25
    assert (result.worst_time, result.worst_value, result.worst_reference) == (1.0, 1.5, 1.0)


def test_band_relative_term_widens_the_tolerance():
    passing = band_check((0.0, 1.0), (5.0, 5.0), (0.0, 1.0), (4.0, 4.0), 0.0, 0.25)
    failing = band_check((0.0, 1.0), (5.5, 5.0), (0.0, 1.0), (4.0, 4.0), 0.0, 0.25)
    assert passing.violations == 0 and failing.violations == 1


def test_band_interpolates_the_reference_linearly():
    result = band_check((1.0,), (1.25,), (0.0, 2.0), (0.0, 2.0), 0.25, 0.0)
    assert result.violations == 0 and result.min_margin == 0.0


def test_band_trace_time_outside_the_reference_span_is_an_error():
    assert code_of(band_check, (0.0, 3.0), (1.0, 1.0), (0.0, 2.0), (1.0, 1.0), 0.25, 0.0) == "CHK-REF-SPAN"
