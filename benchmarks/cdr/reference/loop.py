# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Order independent CDR data, analog clock, PD, pump, and observations."""
from dataclasses import dataclass
from fractions import Fraction
from heapq import heappop, heappush

from benchmarks.cdr.reference.analog import AnalogState, advance_analog
from benchmarks.cdr.reference.pd import AlexanderPD, PulseEvent
from benchmarks.cdr.reference.prbs import Scenario, prbs_events


@dataclass(frozen=True)
class TraceEvent:
    time: Fraction
    signal: str
    value: int


@dataclass(frozen=True)
class Observation:
    time: Fraction
    control: float
    phase: float


@dataclass(frozen=True)
class ReferenceRun:
    events: tuple[TraceEvent, ...]
    observations: tuple[Observation, ...]


def simulate_reference(scenario: Scenario, step_seconds: Fraction) -> ReferenceRun:
    if step_seconds <= 0 or scenario.horizon <= 0 or scenario.observation_period <= 0:
        raise ValueError("invalid reference timing")
    if scenario.horizon % scenario.observation_period:
        raise ValueError("horizon must align with observation grid")
    data = prbs_events(scenario)
    pd = AlexanderPD(scenario.pd_pulse_width)
    state = AnalogState(Fraction(0), scenario.control_initial_volts, scenario.initial_phase_cycles)
    events: list[TraceEvent] = []
    observations: list[Observation] = []
    pending: list[tuple[Fraction, int, PulseEvent]] = []
    sequence = 0
    data_index = 0
    next_observation = Fraction(0)
    sliced: int | None = None
    pump = {"up": 0, "dn": 0}
    current = 0.0
    iterations = 0

    while state.time <= scenario.horizon:
        iterations += 1
        if iterations > 100000:
            raise ValueError("unbounded reference event loop")
        candidates = [scenario.horizon]
        if data_index < len(data):
            candidates.append(data[data_index].time)
        if pending:
            candidates.append(pending[0][0])
        if next_observation <= scenario.horizon:
            candidates.append(next_observation)
        boundary = min(candidates)
        if boundary < state.time:
            raise ValueError("backwards reference boundary")

        crossing = ()
        if boundary > state.time:
            state, crossing = advance_analog(state, boundary, current, scenario, step_seconds)
        now = state.time

        while data_index < len(data) and data[data_index].time == now:
            bit = data[data_index]
            events.append(TraceEvent(now, "input_data", bit.value))
            new_sliced = int(bit.voltage >= scenario.slicer_threshold_volts)
            if new_sliced != sliced:
                sliced = new_sliced
                events.append(TraceEvent(now, "sliced_data", sliced))
            pd.consume(now, "data", sliced)
            data_index += 1

        if crossing:
            clock = crossing[0]
            events.append(TraceEvent(now, "recovered_clock", clock.value))
            emitted = pd.consume(now, "clock", clock.value)
            if clock.value:
                assert sliced is not None
                events.append(TraceEvent(now, "recovered_data", sliced))
            for pulse in emitted:
                heappush(pending, (pulse.time, sequence, pulse))
                sequence += 1

        while pending and pending[0][0] == now:
            _, _, pulse = heappop(pending)
            pump[pulse.signal] = pulse.value
            events.append(TraceEvent(now, pulse.signal, pulse.value))
            current = scenario.pump_current_amperes * (pump["up"] - pump["dn"])

        if now == next_observation:
            observations.append(Observation(now, state.control, state.phase))
            next_observation += scenario.observation_period

        if now == scenario.horizon:
            break
    return ReferenceRun(tuple(events), tuple(observations))
