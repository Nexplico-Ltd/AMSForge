# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Exact physical-time values and co-simulation limits."""

from dataclasses import dataclass
from fractions import Fraction


def normalize_time(value: int | Fraction, *, positive: bool = False) -> Fraction:
    """Normalize an exact nonnegative time value, rejecting floats and bools."""
    if type(value) is int:
        result = Fraction(value)
    elif isinstance(value, Fraction):
        result = value
    else:
        raise ValueError("time must be an exact integer or Fraction")
    if result < 0 or (positive and result == 0):
        qualifier = "positive" if positive else "nonnegative"
        raise ValueError(f"time must be {qualifier}")
    return result


def time_record(value: Fraction) -> dict[str, int]:
    """Encode an exact rational time as a canonical numerator/denominator pair."""
    if not isinstance(value, Fraction):
        raise ValueError("time must be a Fraction")
    return {"numerator": value.numerator, "denominator": value.denominator}


@dataclass(frozen=True, slots=True)
class CosimConfig:
    """Immutable exact-time and same-boundary execution limits."""

    tick_period_seconds: Fraction
    until_seconds: Fraction
    event_time_tolerance_seconds: Fraction = Fraction(0)
    max_same_time_iterations: int = 100
    max_events_per_time: int = 10_000

    def __post_init__(self) -> None:
        for field_name in (
            "tick_period_seconds",
            "until_seconds",
            "event_time_tolerance_seconds",
        ):
            value = getattr(self, field_name)
            try:
                normalized = normalize_time(
                    value, positive=field_name == "tick_period_seconds"
                )
            except ValueError as error:
                raise ValueError(f"{field_name}: {error}") from error
            object.__setattr__(self, field_name, normalized)
        for field_name in ("max_same_time_iterations", "max_events_per_time"):
            value = getattr(self, field_name)
            if type(value) is not int or value <= 0:
                raise ValueError(f"{field_name} must be a positive integer")
