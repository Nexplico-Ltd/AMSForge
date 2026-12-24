# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Backend-neutral passive observations of actual runtime boundaries."""
from dataclasses import dataclass
from fractions import Fraction


@dataclass(frozen=True, slots=True)
class EventCommit:
    target: str
    value: int | float
    time: int | Fraction
    sequence: int
    delta: int | None = None
    phase: str | None = None
    process_id: str = ''
    statement_id: str = ''
    bridge_id: str | None = None
    insertion_sequence: int | None = None
    nominal_time: Fraction | None = None


@dataclass(frozen=True, slots=True)
class BridgeTransfer:
    bridge_id: str
    direction: str
    value: int | float
    time: Fraction
    iteration: int
    sequence: int


@dataclass(frozen=True, slots=True)
class AnalogObservation:
    key: str
    value: float
    native_time_hex: str
    acquisition: str
    requested_time: Fraction | None = None
    evidence: tuple[tuple[str, str | int], ...] = ()
