# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import json

import pytest

from amsforge.spec_check.errors import CheckError
from amsforge.spec_check.spec import Requirement, Window, parse_spec

SHA = "a" * 64
RISE = {"id": "rise", "kind": "rise_time", "signal": "v(out)",
        "window": {"from": "0", "to": "1e-6"}, "levels": {"low": 0.0, "high": 1.0},
        "thresholds": {"low": 0.1, "high": 0.9}, "max": 2.2e-9}
GAIN = {"id": "gain", "kind": "gain", "output": "v(out)", "input": "v(in)",
        "window": {"from": "5e-6", "to": "1e-5"}, "unit": "dB", "min": 19.5, "max": 20.5}
WAVE = {"id": "wave", "kind": "waveform_band", "signal": "v(out)",
        "reference": {"path": "ref/out.csv", "sha256": SHA},
        "window": {"from": "0", "to": "1e-5"}, "band": {"abs": 0.01, "rel": 0.0}}


def doc(*requirements, **extra):
    return json.dumps({"schema_version": "1.0", "requirements": list(requirements), **extra}).encode()


def rejects(content):
    with pytest.raises(CheckError) as info:
        parse_spec(content)
    assert info.value.code == "CHK-SPEC-INVALID"


def changed(base, **updates):
    value = {**base, **updates}
    return {k: v for k, v in value.items() if v is not None}


def test_design_example_parses_to_requirements():
    spec = parse_spec(doc(RISE, GAIN, WAVE))
    rise, gain, wave = spec.requirements
    assert rise == Requirement(id="rise", kind="rise_time", window=Window(0.0, 1e-6), signal="v(out)",
                               levels=(0.0, 1.0), thresholds=(0.1, 0.9), max=2.2e-9)
    assert gain.output == "v(out)" and gain.input == "v(in)" and gain.unit == "dB"
    assert (gain.min, gain.max, gain.basis) == (19.5, 20.5, "peak_to_peak")
    assert (wave.reference_path, wave.reference_sha256, wave.band_abs, wave.band_rel) == ("ref/out.csv", SHA, 0.01, 0.0)


def test_defaults_apply_when_optional_fields_are_absent():
    spec = parse_spec(doc(changed(RISE, levels=None, thresholds=None)))
    rise = spec.requirements[0]
    assert rise.levels == "auto" and rise.thresholds == (0.1, 0.9) and rise.min_edge_points == 5


def test_auto_levels_and_decimal_windows_are_accepted():
    spec = parse_spec(doc(changed(RISE, levels="auto", window={"from": "0.5", "to": "1E3"})))
    assert spec.requirements[0].levels == "auto" and spec.requirements[0].window == Window(0.5, 1000.0)


@pytest.mark.parametrize("content", [
    b"not json",
    b'{"schema_version":"1.0","schema_version":"1.0","requirements":[]}',
    json.dumps({"requirements": [RISE]}).encode(),
    json.dumps({"schema_version": "2.0", "requirements": [RISE]}).encode(),
    doc(RISE, extra_field=1),
    doc(),
    doc(RISE, RISE),
    doc(changed(RISE, id="1bad")),
    doc(changed(RISE, id="x" * 65)),
    doc(changed(RISE, kind="slew_rate")),
    doc(changed(RISE, basis="mean")),
    doc(changed(RISE, max=None)),
    doc(changed(RISE, min=3.0, max=1.0)),
    doc(changed(RISE, window=None)),
    doc(changed(RISE, window={"from": "2e-6", "to": "1e-6"})),
    doc(changed(RISE, window={"from": "-1", "to": "1"})),
    doc(changed(RISE, window={"from": "abc", "to": "1"})),
    doc(changed(RISE, window={"from": 0, "to": 1})),
    doc(changed(RISE, window={"from": "0"})),
    doc(changed(RISE, thresholds={"low": 0.9, "high": 0.1})),
    doc(changed(RISE, thresholds={"low": 0.0, "high": 0.9})),
    doc(changed(RISE, levels="manual")),
    doc(changed(RISE, levels={"low": 1.0, "high": 1.0})),
    doc(changed(RISE, min_edge_points=1)),
    doc(changed(RISE, min_edge_points=2.5)),
    doc(changed(GAIN, unit="ratio")),
    doc(changed(GAIN, basis="rms")),
    doc(changed(GAIN, input=None)),
    doc(changed(WAVE, reference=None)),
    doc(changed(WAVE, reference={"path": "ref.csv", "sha256": "xyz"})),
    doc(changed(WAVE, reference={"path": "/abs.csv", "sha256": SHA})),
    doc(changed(WAVE, reference={"path": "../ref.csv", "sha256": SHA})),
    doc(changed(WAVE, band={"abs": 0.01})),
    doc(changed(WAVE, band={"abs": -1.0, "rel": 0.0})),
    doc(changed(WAVE, min=1.0)),
    doc({"id": "x", "kind": "final_value", "signal": "v(out)", "window": {"from": "0", "to": "1"}}),
    b'{"schema_version":"1.0","requirements":[{"id":"x","kind":"final_value","signal":"v","window":{"from":"0","to":"1"},"min":NaN}]}',
])
def test_invalid_specs_are_rejected(content):
    rejects(content)


def test_all_scalar_kinds_parse():
    base = {"window": {"from": "0", "to": "1"}, "signal": "v(out)", "min": 0.0}
    spec = parse_spec(doc({"id": "a", "kind": "final_value", **base},
                          {"id": "b", "kind": "min_value", **base},
                          {"id": "c", "kind": "max_value", **base},
                          {"id": "d", "kind": "fall_time", **base}))
    assert [r.kind for r in spec.requirements] == ["final_value", "min_value", "max_value", "fall_time"]


def test_numbers_too_large_for_a_float_are_spec_errors_not_crashes():
    rejects(('{"schema_version":"1.0","requirements":[{"id":"x","kind":"max_value","signal":"v","window":'
             '{"from":"0","to":"1"},"max":' + "9" * 400 + "}]}").encode())
