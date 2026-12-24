# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.

from fractions import Fraction

import pytest

from amsforge.runtime.physical_time import CosimConfig, normalize_time, time_record


def test_exact_time_and_encoding():
    assert normalize_time(2) == Fraction(2)
    assert time_record(Fraction(17, 5_000_000_000)) == {
        "numerator": 17,
        "denominator": 5_000_000_000,
    }


def test_config_normalizes_exact_times_and_is_immutable():
    config = CosimConfig(
        tick_period_seconds=2,
        until_seconds=0,
        event_time_tolerance_seconds=Fraction(1, 3),
    )
    assert config.tick_period_seconds == Fraction(2)
    assert config.until_seconds == Fraction(0)
    assert config.event_time_tolerance_seconds == Fraction(1, 3)
    with pytest.raises((AttributeError, TypeError)):
        config.until_seconds = Fraction(1)


@pytest.mark.parametrize("value", [True, 1.0, -1, Fraction(-1, 2)])
def test_normalize_time_rejects_boolean_float_and_negative(value):
    with pytest.raises(ValueError, match="time"):
        normalize_time(value)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("tick_period_seconds", 0),
        ("tick_period_seconds", True),
        ("tick_period_seconds", 1.0),
        ("until_seconds", -1),
        ("event_time_tolerance_seconds", -1),
        ("event_time_tolerance_seconds", 0.5),
        ("max_same_time_iterations", 0),
        ("max_same_time_iterations", True),
        ("max_events_per_time", 1.5),
    ],
)
def test_config_rejects_invalid_field_values(field, value):
    values = {
        "tick_period_seconds": Fraction(1),
        "until_seconds": Fraction(10),
        "event_time_tolerance_seconds": Fraction(0),
        "max_same_time_iterations": 100,
        "max_events_per_time": 10_000,
    }
    values[field] = value
    with pytest.raises(ValueError, match=field):
        CosimConfig(**values)
