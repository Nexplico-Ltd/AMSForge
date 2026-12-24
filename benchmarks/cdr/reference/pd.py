# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Independent Alexander early/center/late sampling reference."""
from dataclasses import dataclass
from fractions import Fraction


@dataclass(frozen=True)
class PulseEvent:
    time: Fraction
    signal: str
    value: int


class AlexanderPD:
    def __init__(self, pulse_width: Fraction):
        if pulse_width <= 0:
            raise ValueError("pulse width must be positive")
        self.pulse_width = pulse_width
        self.last_time = Fraction(0)
        self.data: int | None = None
        self.clock = 0
        self.previous_center: int | None = None
        self.boundary_sample: int | None = None
        self.active_until = Fraction(0)

    def consume(self, time: Fraction, kind: str, value: int) -> tuple[PulseEvent, ...]:
        if time < self.last_time or time < 0:
            raise ValueError("backwards PD time")
        if kind not in ("data", "clock") or type(value) is not int or value not in (0, 1):
            raise ValueError("invalid PD input")
        self.last_time = time
        if kind == "data":
            self.data = value
            return ()
        if self.data is None:
            raise ValueError("clock sample before data")
        if value == self.clock:
            raise ValueError("duplicate clock edge")
        self.clock = value
        if value == 0:
            self.boundary_sample = self.data
            return ()
        signal = None
        if self.previous_center is not None and self.boundary_sample is not None:
            a, b, c = self.previous_center, self.boundary_sample, self.data
            if a != b and b == c:
                signal = "up"
            elif a == b and b != c:
                signal = "dn"
        self.previous_center = self.data
        self.boundary_sample = None
        if signal is None:
            return ()
        if time < self.active_until:
            raise ValueError("overlapping PD pulse")
        self.active_until = time + self.pulse_width
        return (PulseEvent(time, signal, 1), PulseEvent(self.active_until, signal, 0))
