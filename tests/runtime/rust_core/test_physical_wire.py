# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Exact physical time transport rejects lossy and noncanonical boundaries."""
from fractions import Fraction
import pytest
from amsforge.runtime.rust_core.physical_wire import encode_time, decode_time


def test_physical_time_wire_is_exact():
    assert encode_time(Fraction(1, 3)) == ["1", "3"]
    assert encode_time(Fraction(0)) == ["0", "1"]
    assert decode_time(["1", "10000000000000000"]) == Fraction(1, 2**64)


def test_huge_coprime_time_is_lossless():
    value = Fraction(2**4096 + 1, 2**4096)
    assert decode_time(encode_time(value)) == value
    assert decode_time(["1", "de0b6b3a7640000"]) == Fraction(1, 10**18)


@pytest.mark.parametrize("raw", [None, True, 1, 0.5, ("1", "3"), ["1"],
    ["1", "0"], ["-1", "3"], ["01", "3"], ["A", "3"],
    ["2", "6"], ["0", "3"], ["", "1"], [True, "1"], ["1", " 3"]])
def test_decode_rejects_invalid_time(raw):
    with pytest.raises(ValueError):
        decode_time(raw)


@pytest.mark.parametrize("value", [True, 1, 0.5, Fraction(-1, 3), None])
def test_encode_requires_nonnegative_fraction(value):
    with pytest.raises(ValueError):
        encode_time(value)
