# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from fractions import Fraction

import pytest

from benchmarks.cdr.reference.pd import AlexanderPD, PulseEvent


UI = Fraction(1, 10**9)


@pytest.mark.parametrize("triplet, expected", [
    ((0, 0, 0), ()), ((0, 0, 1), ("dn",)),
    ((0, 1, 0), ()), ((0, 1, 1), ("up",)),
    ((1, 0, 0), ("up",)), ((1, 0, 1), ()),
    ((1, 1, 0), ("dn",)), ((1, 1, 1), ()),
])
def test_alexander_truth_table_and_pulse_order(triplet, expected):
    a, b, c = triplet
    pd = AlexanderPD(pulse_width=Fraction(1, 10**10))
    pd.consume(Fraction(0), "data", a)
    assert pd.consume(UI / 2, "clock", 1) == ()
    pd.consume(UI, "data", b)
    assert pd.consume(UI, "clock", 0) == ()
    pd.consume(2 * UI, "data", c)
    result = pd.consume(2 * UI, "clock", 1)
    assert result == tuple(
        PulseEvent(time, signal, value)
        for signal in expected
        for time, value in ((2 * UI, 1), (2 * UI + UI / 10, 0))
    )


def test_data_at_clock_boundary_is_sampled_before_clock():
    pd = AlexanderPD(pulse_width=UI / 10)
    pd.consume(Fraction(0), "data", 0)
    pd.consume(UI / 2, "clock", 1)
    pd.consume(UI, "clock", 0)
    pd.consume(2 * UI, "data", 1)
    assert pd.consume(2 * UI, "clock", 1)[0] == PulseEvent(2 * UI, "dn", 1)


def test_pd_rejects_missing_data_and_backwards_time():
    pd = AlexanderPD(pulse_width=UI / 10)
    with pytest.raises(ValueError, match="data"):
        pd.consume(Fraction(0), "clock", 1)
    pd.consume(Fraction(0), "data", 0)
    pd.consume(UI, "clock", 1)
    with pytest.raises(ValueError, match="time"):
        pd.consume(UI / 2, "data", 1)


def test_pd_rejects_overlapping_pulses():
    pd = AlexanderPD(pulse_width=2 * UI)
    for time, kind, value in [
        (Fraction(0), "data", 0), (UI / 2, "clock", 1),
        (UI, "data", 1), (UI, "clock", 0),
        (2 * UI, "clock", 1), (5 * UI / 2, "clock", 0),
        (3 * UI, "data", 0),
    ]:
        pd.consume(time, kind, value)
    with pytest.raises(ValueError, match="overlap"):
        pd.consume(3 * UI, "clock", 1)
