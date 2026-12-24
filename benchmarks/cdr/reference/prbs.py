# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Independent exact-time PRBS7 and NRZ stimulus."""
from dataclasses import dataclass
from fractions import Fraction
import json
import math
from pathlib import Path


@dataclass(frozen=True)
class Scenario:
    bit_period: Fraction
    horizon: Fraction
    seed: int
    nrz_low_volts: float
    nrz_high_volts: float
    jitter_seconds: float
    channel: str
    initial_frequency_hz: float
    nominal_frequency_hz: float
    initial_phase_cycles: float
    vco_gain_hz_per_volt: float
    control_initial_volts: float
    capacitance_farads: float
    resistance_ohms: float
    pump_current_amperes: float
    slicer_threshold_volts: float
    event_priority: tuple[str, ...]
    pd_pulse_width: Fraction
    observation_period: Fraction
    crossing_resolution: Fraction


@dataclass(frozen=True)
class BitEvent:
    time: Fraction
    index: int
    value: int
    voltage: float


def _fraction(value: dict, name: str) -> Fraction:
    if set(value) != {"numerator", "denominator"} or any(type(x) is not int for x in value.values()):
        raise ValueError(f"invalid {name}")
    try:
        return Fraction(**value)
    except ZeroDivisionError as exc:
        raise ValueError(f"invalid {name}") from exc


def load_scenario(path: Path) -> Scenario:
    raw = json.loads(Path(path).read_text())
    if raw.get("schema_version") != "1.0" or raw.get("name") != "prbs7-gigabit-nominal":
        raise ValueError("unsupported CDR scenario")
    timing, prbs, nrz, loop = (raw[key] for key in ("timing", "prbs", "nrz", "loop"))
    bit_period = _fraction(timing["bit_period_seconds"], "bit period")
    horizon = _fraction(timing["horizon_seconds"], "horizon")
    if bit_period <= 0 or horizon <= 0 or horizon % bit_period:
        raise ValueError("invalid CDR timing")
    if prbs.get("order") != 7 or prbs.get("polynomial") != "x^7+x^6+1" or prbs.get("shift") != "right" or prbs.get("output_bit") != 0:
        raise ValueError("unsupported PRBS profile")
    vals = {name: float(loop[name]) for name in (
        "initial_frequency_hz", "nominal_frequency_hz", "initial_phase_cycles",
        "vco_gain_hz_per_volt", "control_initial_volts", "capacitance_farads",
        "resistance_ohms", "pump_current_amperes", "slicer_threshold_volts")}
    vals.update(nrz_low_volts=float(nrz["low_volts"]), nrz_high_volts=float(nrz["high_volts"]), jitter_seconds=float(timing["jitter_seconds"]))
    if not all(map(math.isfinite, vals.values())):
        raise ValueError("nonfinite CDR scenario value")
    if any(vals[name] <= 0 for name in ("initial_frequency_hz", "nominal_frequency_hz", "vco_gain_hz_per_volt", "capacitance_farads", "resistance_ohms", "pump_current_amperes")):
        raise ValueError("nonpositive CDR physical setting")
    if vals["nrz_low_volts"] >= vals["slicer_threshold_volts"] or vals["slicer_threshold_volts"] >= vals["nrz_high_volts"]:
        raise ValueError("invalid slicer threshold")
    pd = raw["pd"]
    if pd.get("center_edge") != "rising" or pd.get("boundary_edge") != "falling" or pd.get("initial_clock") != 0:
        raise ValueError("unsupported Alexander PD profile")
    pulse_width = _fraction(pd["pulse_width_seconds"], "PD pulse width")
    if pulse_width <= 0 or pulse_width >= bit_period / 2:
        raise ValueError("invalid PD pulse width")
    observation_period = _fraction(timing["observation_period_seconds"], "observation period")
    crossing_resolution = _fraction(timing["crossing_resolution_seconds"], "crossing resolution")
    if observation_period <= 0 or crossing_resolution <= 0:
        raise ValueError("invalid observation or crossing resolution")
    return Scenario(bit_period=bit_period, horizon=horizon, seed=prbs["seed"], channel=raw["channel"],
                    event_priority=tuple(raw["event_priority"]), pd_pulse_width=pulse_width,
                    observation_period=observation_period, crossing_resolution=crossing_resolution, **vals)


def prbs_events(scenario: Scenario) -> tuple[BitEvent, ...]:
    if type(scenario.seed) is not int or not 1 <= scenario.seed < 128:
        raise ValueError("PRBS seed must be a nonzero 7-bit integer")
    if scenario.jitter_seconds != 0 or scenario.channel != "unity":
        raise ValueError("unsupported CDR stimulus profile")
    state = scenario.seed
    events = []
    for index in range(int(scenario.horizon / scenario.bit_period)):
        bit = state & 1
        events.append(BitEvent(index * scenario.bit_period, index, bit,
                               scenario.nrz_high_volts if bit else scenario.nrz_low_volts))
        state = (state >> 1) | (((state ^ (state >> 1)) & 1) << 6)
    return tuple(events)
