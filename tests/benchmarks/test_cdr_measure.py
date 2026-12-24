# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from copy import deepcopy
from fractions import Fraction
import json

import pytest

from benchmarks.cdr.measure import measure_cdr


UI = Fraction(1, 10**9)
POLICY = {
    "schema_version": "1.0",
    "timing": {"ui_seconds": {"numerator": 1, "denominator": 10**9},
               "horizon_seconds": {"numerator": 16, "denominator": 10**9},
               "window_bits": 4, "steady_state_windows": 2,
               "acquisition_persistence_windows": 2, "pipeline_delay_bits": 0,
               "minimum_postlock_bits": 4},
    "lock": {"frequency_ppm": 1000, "phase_peak_ui": 0.2},
    "phase": {"pairing": "nearest_falling_edge", "max_pairing_ui": 0.5},
}


def _record(time, **fields):
    return {"time": {"numerator": time.numerator, "denominator": time.denominator}, **fields}


def _fixture(tmp_path, offset=Fraction(0)):
    stimulus = [_record(n * UI, index=n, value=n % 2, voltage=1.8 if n % 2 else 0.0)
                for n in range(16)]
    events = []
    for n in range(16):
        t = n * UI
        events.append(_record(t, signal="input_data", value=n % 2))
        events.append(_record(t, signal="sliced_data", value=n % 2))
        events.append(_record(t + UI / 2 + offset, signal="recovered_clock", value=1))
        events.append(_record(t + UI / 2 + offset, signal="recovered_data", value=n % 2))
        if n < 15:
            events.append(_record(t + UI + offset, signal="recovered_clock", value=0))
    events.extend([
        _record(2 * UI + UI / 4, signal="up", value=1),
        _record(2 * UI + 7 * UI / 20, signal="up", value=0),
        _record(6 * UI + UI / 4, signal="dn", value=1),
        _record(6 * UI + 7 * UI / 20, signal="dn", value=0),
    ])
    priority = {"input_data": 0, "sliced_data": 1, "recovered_clock": 2,
                "recovered_data": 3, "up": 4, "dn": 4}
    events.sort(key=lambda row: (Fraction(**row["time"]), priority[row["signal"]]))
    waveforms = [_record(n * UI, control=n / 16, phase=n + 0.25) for n in range(17)]
    paths = [tmp_path / name for name in ("events.ndjson", "waveforms.ndjson", "stimulus.ndjson")]
    for path, rows in zip(paths, (events, waveforms, stimulus)):
        path.write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in rows))
    return paths


def test_measurement_pins_window_frequency_phase_and_recovery(tmp_path):
    paths = _fixture(tmp_path, offset=UI / 10)
    result = measure_cdr(*paths, deepcopy(POLICY))
    assert result["locked"] is True
    assert result["acquisition_seconds"] == 0.0
    assert len(result["windows"]) == 4
    assert result["windows"][0]["frequency_error_ppm"] == pytest.approx(0.0)
    assert result["phase_error"]["peak_seconds"] == pytest.approx(1e-10)
    assert result["phase_error"]["bias_seconds"] == pytest.approx(1e-10)
    assert result["control"]["final_volts"] == 1.0
    assert result["activity"]["up_pulses"] == 1
    assert result["activity"]["dn_pulses"] == 1
    assert result["activity"]["up_high_seconds"] == pytest.approx(1e-10)
    assert result["activity"]["dn_high_seconds"] == pytest.approx(1e-10)
    assert result["recovered_data"] == {"compared_bits": 16, "bit_errors": 0, "correct_fraction": 1.0}


def test_measurement_rejects_missing_waveform_grid_point(tmp_path):
    paths = _fixture(tmp_path)
    rows = paths[1].read_text().splitlines()
    paths[1].write_text("\n".join(rows[:-1]) + "\n")
    with pytest.raises(ValueError, match="waveform"):
        measure_cdr(*paths, deepcopy(POLICY))


def test_measurement_rejects_shifted_stimulus_phase(tmp_path):
    paths = _fixture(tmp_path)
    rows = [json.loads(line) for line in paths[2].read_text().splitlines()]
    rows[0]["value"] = 1
    paths[2].write_text("".join(json.dumps(row) + "\n" for row in rows))
    with pytest.raises(ValueError, match="stimulus"):
        measure_cdr(*paths, deepcopy(POLICY))


def test_measurement_rejects_nonfinite_and_duplicate_trace(tmp_path):
    paths = _fixture(tmp_path)
    with paths[0].open("a") as stream:
        stream.write(json.dumps(_record(16 * UI, signal="up", value=float("nan"))) + "\n")
    with pytest.raises(ValueError, match="event"):
        measure_cdr(*paths, deepcopy(POLICY))


def test_measurement_rejects_too_few_postlock_bits(tmp_path):
    paths = _fixture(tmp_path)
    policy = deepcopy(POLICY)
    policy["timing"]["minimum_postlock_bits"] = 17
    with pytest.raises(ValueError, match="postlock"):
        measure_cdr(*paths, policy)


def test_measurement_rejects_clock_before_data_at_same_time(tmp_path):
    paths = _fixture(tmp_path)
    rows = [json.loads(line) for line in paths[0].read_text().splitlines()]
    at_ui = [i for i, row in enumerate(rows) if Fraction(**row["time"]) == UI]
    clock = next(i for i in at_ui if rows[i]["signal"] == "recovered_clock")
    data = next(i for i in at_ui if rows[i]["signal"] == "input_data")
    rows[clock], rows[data] = rows[data], rows[clock]
    paths[0].write_text("".join(json.dumps(row) + "\n" for row in rows))
    with pytest.raises(ValueError, match="order"):
        measure_cdr(*paths, deepcopy(POLICY))
