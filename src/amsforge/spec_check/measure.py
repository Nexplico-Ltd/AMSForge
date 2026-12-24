# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Pure, deterministic waveform measurements on already-windowed float sequences."""
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
import math

from .errors import CheckError


def window_slice(times: tuple[float, ...], start: float, stop: float) -> slice:
    low, high = bisect_left(times, start), bisect_right(times, stop)
    if high <= low:
        raise CheckError("CHK-WINDOW-EMPTY", f"no trace points inside the window [{start}, {stop}]")
    return slice(low, high)


@dataclass(frozen=True)
class Edge:
    duration: float
    start_time: float
    end_time: float
    points: int


def _crossing(times, values, level: float, rising: bool, first: int) -> tuple[float, int] | None:
    for i in range(first, len(values) - 1):
        before, after = values[i], values[i + 1]
        crossed = before < level <= after if rising else before > level >= after
        if crossed:
            span = times[i + 1] - times[i]
            if span == 0:
                return times[i], i
            return times[i] + (level - before) * span / (after - before), i
    return None


def edge_time(times, values, *, rising: bool, levels, thresholds: tuple[float, float],
              min_edge_points: int) -> Edge:
    if levels == "auto":
        low, high = min(values), max(values)
        if not low < high:
            raise CheckError("CHK-LEVELS", "signal is flat inside the window; 'auto' levels need a swing")
    else:
        low, high = levels
    low_level = low + thresholds[0] * (high - low)
    high_level = low + thresholds[1] * (high - low)
    first_level, second_level = (low_level, high_level) if rising else (high_level, low_level)
    first = _crossing(times, values, first_level, rising, 0)
    second = None if first is None else _crossing(times, values, second_level, rising, first[1])
    if first is None or second is None:
        raise CheckError("CHK-NO-CROSSING", "the signal does not complete the requested edge inside the window")
    start, end = first[0], second[0]
    points = sum(1 for t in times if start <= t <= end)
    if points < min_edge_points:
        raise CheckError("CHK-EDGE-POINTS", f"only {points} trace points inside the edge; need at least {min_edge_points}")
    return Edge(end - start, start, end, points)


def peak_to_peak(values) -> float:
    return max(values) - min(values)


def time_weighted_mean(times, values) -> float:
    if len(times) < 2 or times[-1] - times[0] <= 0:
        raise CheckError("CHK-WINDOW-EMPTY", "a time-weighted mean needs at least two points spanning positive time")
    area = 0.0
    for i in range(len(times) - 1):
        area += (values[i] + values[i + 1]) / 2 * (times[i + 1] - times[i])
    return area / (times[-1] - times[0])


def gain(out_times, out_values, in_values, *, basis: str, unit: str) -> float:
    if not len(out_times) == len(out_values) == len(in_values):
        raise CheckError("CHK-TRACE-INVALID", "gain signals differ in length")
    if basis == "peak_to_peak":
        denominator, numerator = peak_to_peak(in_values), peak_to_peak(out_values)
    else:
        denominator, numerator = time_weighted_mean(out_times, in_values), time_weighted_mean(out_times, out_values)
    if denominator == 0:
        raise CheckError("CHK-GAIN-DOMAIN", "the input signal has zero swing or mean in the window")
    ratio = numerator / denominator
    if unit == "dB":
        if ratio <= 0:
            raise CheckError("CHK-GAIN-DOMAIN", "the gain ratio is not positive, so it has no decibel value")
        return 20 * math.log10(ratio)
    return ratio


@dataclass(frozen=True)
class Band:
    evaluated: int
    violations: int
    min_margin: float
    worst_time: float
    worst_value: float
    worst_reference: float


def _interpolate(ref_times, ref_values, time: float) -> float:
    if time < ref_times[0] or time > ref_times[-1]:
        raise CheckError("CHK-REF-SPAN", f"trace time {time} is outside the reference span [{ref_times[0]}, {ref_times[-1]}]")
    i = bisect_right(ref_times, time) - 1
    if i == len(ref_times) - 1:
        return ref_values[-1]
    t0, t1 = ref_times[i], ref_times[i + 1]
    return ref_values[i] + (time - t0) * (ref_values[i + 1] - ref_values[i]) / (t1 - t0)


def band_check(times, values, ref_times, ref_values, abs_tol: float, rel_tol: float) -> Band:
    if not times:
        raise CheckError("CHK-WINDOW-EMPTY", "no trace points to compare")
    violations, worst = 0, None
    for time, value in zip(times, values):
        reference = _interpolate(ref_times, ref_values, time)
        margin = (abs_tol + rel_tol * abs(reference)) - abs(value - reference)
        if margin < 0:
            violations += 1
        if worst is None or margin < worst[0]:
            worst = (margin, time, value, reference)
    return Band(len(times), violations, worst[0], worst[1], worst[2], worst[3])
