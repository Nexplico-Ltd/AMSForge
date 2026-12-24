# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Strict exact physical-time transport at the optional native boundary."""
from fractions import Fraction
import re

_HEX = re.compile(r"(?:0|[1-9a-f][0-9a-f]*)\Z")


def encode_time(value: Fraction) -> list[str]:
    if not isinstance(value, Fraction) or value < 0:
        raise ValueError("physical time must be a nonnegative Fraction")
    return [format(value.numerator, "x"), format(value.denominator, "x")]


def decode_time(raw: object) -> Fraction:
    if (type(raw) is not list or len(raw) != 2 or
            any(type(v) is not str or not _HEX.fullmatch(v) for v in raw)):
        raise ValueError("invalid physical time encoding")
    numerator, denominator = (int(v, 16) for v in raw)
    if denominator == 0:
        raise ValueError("physical time denominator must be positive")
    value = Fraction(numerator, denominator)
    if encode_time(value) != raw:
        raise ValueError("noncanonical physical time encoding")
    return value
