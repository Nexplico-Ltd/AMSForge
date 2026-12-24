# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Independent RK4 RC/VCO equations and first-crossing search."""
from dataclasses import dataclass
from fractions import Fraction
import math

from benchmarks.cdr.reference.prbs import Scenario


@dataclass(frozen=True)
class AnalogState:
    time: Fraction
    control: float
    phase: float


@dataclass(frozen=True)
class Crossing:
    time: Fraction
    value: int


def _rk4(state: AnalogState, duration: Fraction, current: float, scenario: Scenario) -> AnalogState:
    h = float(duration)
    if not math.isfinite(current):
        raise ValueError("nonfinite pump current")

    def derivative(v: float) -> tuple[float, float]:
        return ((current - v / scenario.resistance_ohms) / scenario.capacitance_farads,
                scenario.initial_frequency_hz + scenario.vco_gain_hz_per_volt * v)

    k1v, k1p = derivative(state.control)
    k2v, k2p = derivative(state.control + h * k1v / 2)
    k3v, k3p = derivative(state.control + h * k2v / 2)
    k4v, k4p = derivative(state.control + h * k3v)
    result = AnalogState(state.time + duration,
                         state.control + h * (k1v + 2 * k2v + 2 * k3v + k4v) / 6,
                         state.phase + h * (k1p + 2 * k2p + 2 * k3p + k4p) / 6)
    if not math.isfinite(result.control) or not math.isfinite(result.phase):
        raise ValueError("nonfinite analog state")
    if derivative(result.control)[1] <= 0:
        raise ValueError("nonpositive VCO frequency")
    return result


def advance_analog(state: AnalogState, to_time: Fraction, current_amperes: float,
                   scenario: Scenario, max_step_seconds: Fraction) -> tuple[AnalogState, tuple[Crossing, ...]]:
    """Stop at the first clock crossing, or at `to_time` if none occurs."""
    if to_time < state.time or max_step_seconds <= 0:
        raise ValueError("invalid analog advance time")
    while state.time < to_time:
        duration = min(to_time - state.time, max_step_seconds)
        end = _rk4(state, duration, current_amperes, scenario)
        delta = end.phase - state.phase
        if delta >= 0.5:
            raise ValueError("unresolved multiple clock crossings in one step")
        if delta <= 0:
            raise ValueError("nonpositive VCO phase advance")
        target = (math.floor(state.phase * 2) + 1) / 2
        if end.phase >= target - 1e-12:
            if abs(end.phase - target) <= 1e-12:
                at = end
            else:
                left, right = Fraction(0), duration
                while right - left > scenario.crossing_resolution:
                    mid = (left + right) / 2
                    if _rk4(state, mid, current_amperes, scenario).phase < target:
                        left = mid
                    else:
                        right = mid
                at = _rk4(state, right, current_amperes, scenario)
            # Keep the integrated remainder at the accepted bracket endpoint.
            # Only snap a roundoff value just below the target.
            at = AnalogState(at.time, at.control, max(at.phase, target))
            return at, (Crossing(at.time, 1 if int(target * 2) % 2 == 0 else 0),)
        state = end
    return state, ()
