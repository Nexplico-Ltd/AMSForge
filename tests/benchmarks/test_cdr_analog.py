# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from dataclasses import replace
from fractions import Fraction
import math
from pathlib import Path

import pytest

from benchmarks.cdr.reference.analog import AnalogState, Crossing, advance_analog
from benchmarks.cdr.reference.prbs import load_scenario


SCENARIO = Path(__file__).parents[2] / "benchmarks/cdr/scenario.json"


def test_positive_pump_raises_control_to_analytic_rc_value():
    scenario = replace(load_scenario(SCENARIO), initial_frequency_hz=1e6)
    state = AnalogState(Fraction(0), 0.0, 0.75)
    end, crossings = advance_analog(state, Fraction(1, 10**9), scenario.pump_current_amperes,
                                    scenario, Fraction(1, 10**11))
    expected = scenario.pump_current_amperes * scenario.resistance_ohms * (
        1 - math.exp(-1e-9 / (scenario.resistance_ohms * scenario.capacitance_farads)))
    assert end.control == pytest.approx(expected, rel=1e-9)
    assert crossings == ()


def test_vco_rising_crossing_at_step_endpoint_is_emitted_once():
    scenario = replace(load_scenario(SCENARIO), initial_frequency_hz=1e9, vco_gain_hz_per_volt=0)
    state = AnalogState(Fraction(0), 0.0, 0.75)
    end, crossings = advance_analog(state, Fraction(1, 4 * 10**9), 0.0,
                                    scenario, Fraction(1, 4 * 10**9))
    assert end.time == Fraction(1, 4 * 10**9)
    assert crossings == (Crossing(Fraction(1, 4 * 10**9), 1),)
    next_end, next_crossings = advance_analog(end, Fraction(3, 10**10), 0.0,
                                              scenario, Fraction(1, 10**11))
    assert next_end.time == Fraction(3, 10**10)
    assert next_crossings == ()


def test_step_that_can_hide_two_clock_crossings_fails():
    scenario = replace(load_scenario(SCENARIO), initial_frequency_hz=2e9, vco_gain_hz_per_volt=0)
    with pytest.raises(ValueError, match="crossing"):
        advance_analog(AnalogState(Fraction(0), 0.0, 0.75), Fraction(1, 10**9),
                       0.0, scenario, Fraction(1, 10**9))


def test_repeated_crossings_preserve_continuous_phase():
    scenario = replace(load_scenario(SCENARIO), vco_gain_hz_per_volt=0.0)
    state = AnalogState(Fraction(0), 0.0, 0.6)
    for index in range(80):
        state, crossings = advance_analog(state, Fraction(50, 10**9), 0.0,
                                          scenario, Fraction(1, 10**11))
        assert len(crossings) == 1
        target = Fraction(1) + Fraction(index, 2)
        exact_time = (target - Fraction(3, 5)) / 995000000
        assert abs(state.time - exact_time) <= scenario.crossing_resolution
        assert abs(state.phase - (0.6 + 995e6 * float(state.time))) < 1e-10
