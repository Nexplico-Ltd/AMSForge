# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Strict, independent CDR trace validation and windowed measurements."""
from bisect import bisect_left
from fractions import Fraction
import json
import math
from pathlib import Path


def _number(value, label: str) -> float:
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError(f"invalid {label} value")
    return float(value)


def _time(value, label: str) -> Fraction:
    if type(value) is not dict or set(value) != {"numerator", "denominator"} or any(type(v) is not int for v in value.values()):
        raise ValueError(f"invalid {label} time")
    try:
        return Fraction(**value)
    except ZeroDivisionError as exc:
        raise ValueError(f"invalid {label} time") from exc


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _rows(path: Path, label: str, horizon: Fraction):
    rows = []
    previous = Fraction(-1)
    try:
        with Path(path).open() as stream:
            for line in stream:
                if not line.strip():
                    raise ValueError("blank record")
                row = json.loads(line, object_pairs_hook=_unique_pairs,
                                 parse_constant=lambda value: (_ for _ in ()).throw(ValueError("nonfinite JSON")))
                if type(row) is not dict:
                    raise ValueError("record is not an object")
                time = _time(row.get("time"), label)
                if time < previous or time > horizon:
                    raise ValueError("nonmonotone or out-of-range time")
                previous = time
                rows.append((time, row))
    except (OSError, json.JSONDecodeError, TypeError, KeyError, ValueError) as exc:
        raise ValueError(f"invalid {label} input: {exc}") from exc
    if not rows:
        raise ValueError(f"empty {label} input")
    return rows


def _activity(events, signal: str, start: Fraction, end: Fraction):
    total = Fraction(0)
    count = 0
    level = 0
    since = Fraction(0)
    for time, name, value in events:
        if name != signal:
            continue
        if level:
            total += max(Fraction(0), min(time, end) - max(since, start))
        if value and start <= time < end:
            count += 1
        level = value
        since = time
    if level:
        total += max(Fraction(0), end - max(since, start))
    return count, float(total)


def measure_cdr(events_path: Path, waveforms_path: Path, stimulus_path: Path, policy: dict) -> dict:
    if policy.get("schema_version") != "1.0" or policy.get("phase", {}).get("pairing") != "nearest_falling_edge":
        raise ValueError("unsupported CDR measurement policy")
    timing = policy["timing"]
    ui = _time(timing["ui_seconds"], "policy UI")
    horizon = _time(timing["horizon_seconds"], "policy horizon")
    window_bits = timing["window_bits"]
    steady = timing["steady_state_windows"]
    persistence = timing["acquisition_persistence_windows"]
    latency = timing["pipeline_delay_bits"]
    minimum_bits = timing["minimum_postlock_bits"]
    if ui <= 0 or horizon <= 0 or horizon % ui or any(type(v) is not int for v in (window_bits, steady, persistence, latency, minimum_bits)):
        raise ValueError("invalid CDR measurement timing")
    total_bits = int(horizon / ui)
    if window_bits <= 0 or total_bits % window_bits or steady <= 0 or persistence <= 0 or latency < 0 or minimum_bits <= 0:
        raise ValueError("invalid CDR measurement windows")
    n_windows = total_bits // window_bits
    if n_windows < max(steady, persistence):
        raise ValueError("insufficient CDR measurement windows")

    stimulus_rows = _rows(stimulus_path, "stimulus", horizon)
    if len(stimulus_rows) != total_bits:
        raise ValueError("incomplete stimulus")
    bits = []
    for index, (time, row) in enumerate(stimulus_rows):
        if time != index * ui or row.get("index") != index or type(row.get("value")) is not int or row["value"] not in (0, 1):
            raise ValueError("invalid stimulus index, time, or bit")
        _number(row.get("voltage"), "stimulus voltage")
        bits.append(row["value"])

    waveform_rows = _rows(waveforms_path, "waveform", horizon)
    if len(waveform_rows) != total_bits + 1:
        raise ValueError("incomplete waveform grid")
    controls = []
    for index, (time, row) in enumerate(waveform_rows):
        if time != index * ui:
            raise ValueError("misaligned waveform grid")
        controls.append(_number(row.get("control"), "waveform control"))
        _number(row.get("phase"), "waveform phase")

    event_rows = _rows(events_path, "event", horizon)
    events = []
    seen_input = []
    rising = []
    falling = []
    recovered = []
    levels = {"recovered_clock": 0, "up": 0, "dn": 0}
    priority = {"input_data": 0, "sliced_data": 1, "recovered_clock": 2,
                "recovered_data": 3, "up": 4, "dn": 4}
    last_time, last_priority = Fraction(-1), -1
    for time, row in event_rows:
        signal, value = row.get("signal"), row.get("value")
        if signal not in ("input_data", "sliced_data", "recovered_clock", "recovered_data", "up", "dn") or type(value) is not int or value not in (0, 1):
            raise ValueError("invalid event signal or value")
        if time == last_time and priority[signal] < last_priority:
            raise ValueError("invalid same-time event order")
        last_time, last_priority = time, priority[signal]
        events.append((time, signal, value))
        if signal in levels:
            if levels[signal] == value:
                raise ValueError("duplicate event level")
            levels[signal] = value
        if signal == "input_data":
            seen_input.append((time, value))
        elif signal == "recovered_clock":
            (rising if value else falling).append(time)
        elif signal == "recovered_data":
            recovered.append((time, value))
    if seen_input != [(index * ui, bit) for index, bit in enumerate(bits)]:
        raise ValueError("stimulus and input event phase mismatch")
    if not rising or not falling or [t for t, _ in recovered] != rising:
        raise ValueError("missing recovered event or clock edge")

    transitions = [index * ui for index in range(1, total_bits) if bits[index] != bits[index - 1]]
    phase_pairs = []
    for time in transitions:
        pos = bisect_left(falling, time)
        candidates = falling[max(0, pos - 1):min(len(falling), pos + 1)]
        if not candidates:
            raise ValueError("missing phase pairing edge")
        nearest = min(candidates, key=lambda edge: (abs(edge - time), edge))
        phase_pairs.append((time, nearest - time))

    frequency_limit = _number(policy["lock"]["frequency_ppm"], "frequency limit")
    phase_limit = _number(policy["lock"]["phase_peak_ui"], "phase limit")
    pairing_limit = _number(policy["phase"]["max_pairing_ui"], "phase pairing limit")
    windows = []
    for index in range(n_windows):
        start, end = index * window_bits * ui, (index + 1) * window_bits * ui
        clock_edges = [t for t in rising if start <= t < end]
        if len(clock_edges) < 2:
            raise ValueError("insufficient recovered clock edges")
        frequency = (len(clock_edges) - 1) / float(clock_edges[-1] - clock_edges[0])
        ppm = (frequency * float(ui) - 1) * 1e6
        phases = [difference for time, difference in phase_pairs if start <= time < end]
        if not phases:
            raise ValueError("missing data transitions in measurement window")
        peak = max(abs(float(value)) for value in phases)
        up_count, up_duration = _activity(events, "up", start, end)
        dn_count, dn_duration = _activity(events, "dn", start, end)
        windows.append({"start_seconds": float(start), "end_seconds": float(end),
                        "frequency_error_ppm": ppm, "phase_peak_seconds": peak,
                        "phase_bias_seconds": sum(map(float, phases)) / len(phases),
                        "up_pulses": up_count, "dn_pulses": dn_count,
                        "up_high_seconds": up_duration, "dn_high_seconds": dn_duration,
                        "locked": abs(ppm) <= frequency_limit and peak <= phase_limit * float(ui)
                        and peak <= pairing_limit * float(ui)})

    locked = all(window["locked"] for window in windows[-persistence:])
    acquisition = None
    if locked:
        first = n_windows
        for index in range(n_windows - 1, -1, -1):
            if not windows[index]["locked"]:
                break
            first = index
        acquisition = first * window_bits * ui
    decisions = []
    if acquisition is not None:
        for time, value in recovered:
            if time < acquisition:
                continue
            index = int(time / ui) - latency
            if not 0 <= index < len(bits):
                raise ValueError("recovered data outside stimulus range")
            decisions.append(value == bits[index])
        if len(decisions) < minimum_bits:
            raise ValueError("insufficient postlock recovered bits")
    tail_start = (n_windows - steady) * window_bits * ui
    tail_phases = [float(difference) for time, difference in phase_pairs if time >= tail_start]
    return {"locked": locked, "acquisition_seconds": float(acquisition) if acquisition is not None else None,
            "windows": windows,
            "steady_state_frequency_error_ppm": sum(w["frequency_error_ppm"] for w in windows[-steady:]) / steady,
            "phase_error": {"peak_seconds": max(map(abs, tail_phases)),
                            "bias_seconds": sum(tail_phases) / len(tail_phases)},
            "control": {"final_volts": controls[-1], "minimum_volts": min(controls),
                        "maximum_volts": max(controls), "trajectory_volts": controls},
            "activity": {"up_pulses": sum(w["up_pulses"] for w in windows),
                         "dn_pulses": sum(w["dn_pulses"] for w in windows),
                         "up_high_seconds": sum(w["up_high_seconds"] for w in windows),
                         "dn_high_seconds": sum(w["dn_high_seconds"] for w in windows)},
            "recovered_data": {"compared_bits": len(decisions), "bit_errors": decisions.count(False),
                               "correct_fraction": sum(decisions) / len(decisions) if decisions else 0.0},
            "units": {"time": "seconds", "voltage": "volts", "frequency_error": "ppm"}}
