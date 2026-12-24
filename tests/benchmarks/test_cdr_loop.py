# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from dataclasses import replace
from fractions import Fraction
from pathlib import Path

from benchmarks.cdr.reference.loop import simulate_reference, TraceEvent
from benchmarks.cdr.reference.prbs import load_scenario


SCENARIO = Path(__file__).parents[2] / "benchmarks/cdr/scenario.json"
UI = Fraction(1, 10**9)


def test_loop_samples_sliced_data_and_covers_horizon():
    scenario = replace(load_scenario(SCENARIO), horizon=3 * UI,
                       initial_frequency_hz=1e9, initial_phase_cycles=0.75,
                       vco_gain_hz_per_volt=0)
    run = simulate_reference(scenario, UI / 100)
    assert run.observations[0].time == 0
    assert run.observations[-1].time == scenario.horizon
    assert [(e.time, e.value) for e in run.events if e.signal == "recovered_data"] == [
        (UI / 4, 1), (5 * UI / 4, 0), (9 * UI / 4, 0)]
    assert [e.time for e in run.events] == sorted(e.time for e in run.events)


def test_coincident_data_update_precedes_recovered_clock_sample():
    scenario = replace(load_scenario(SCENARIO), horizon=2 * UI,
                       initial_frequency_hz=5e8, initial_phase_cycles=0.5,
                       vco_gain_hz_per_volt=0)
    run = simulate_reference(scenario, UI / 100)
    simultaneous = [e for e in run.events if e.time == UI]
    assert simultaneous[:3] == [
        TraceEvent(UI, "input_data", 0),
        TraceEvent(UI, "sliced_data", 0),
        TraceEvent(UI, "recovered_clock", 1),
    ]
    assert TraceEvent(UI, "recovered_data", 0) in simultaneous
