# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from dataclasses import replace
from fractions import Fraction
from pathlib import Path

import pytest

from benchmarks.cdr.reference.prbs import load_scenario, prbs_events


SCENARIO = Path(__file__).parents[2] / "benchmarks/cdr/scenario.json"


def test_prbs7_pins_bit_order_and_full_period():
    scenario = load_scenario(SCENARIO)
    events = prbs_events(scenario)
    assert [event.value for event in events[:16]] == [
        1, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 1, 1, 0
    ]
    assert [event.value for event in events[127:143]] == [event.value for event in events[:16]]
    assert len(events) == 4096
    assert sum(event.value for event in events[:127]) == 64


def test_prbs_events_use_exact_ui_boundaries_and_nrz_levels():
    events = prbs_events(load_scenario(SCENARIO))
    assert [(event.time, event.index, event.value, event.voltage) for event in events[:3]] == [
        (Fraction(0), 0, 1, 1.8),
        (Fraction(1, 10**9), 1, 0, 0.0),
        (Fraction(2, 10**9), 2, 0, 0.0),
    ]
    assert events[-1].time == Fraction(4095, 10**9)


def test_prbs_rejects_all_zero_seed():
    scenario = load_scenario(SCENARIO)
    with pytest.raises(ValueError, match="seed"):
        prbs_events(replace(scenario, seed=0))
