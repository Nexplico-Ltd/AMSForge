# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Immutable recording contracts independent of native vector names."""
from dataclasses import dataclass
from fractions import Fraction
from amsforge.frontend.source import SourceSpan
from amsforge.probes.model import ValidatedProbePlan


class RecordingError(ValueError):
    def __init__(self, code: str, message: str, *, span: SourceSpan | None = None):
        super().__init__(message)
        self.code, self.span = code, span


@dataclass(frozen=True, slots=True)
class RequestedGrid:
    start: Fraction
    step: Fraction
    stop: Fraction


@dataclass(frozen=True, slots=True)
class RecordingPolicy:
    accepted_analog_samples: bool
    requested_times: tuple[Fraction, ...] = ()
    requested_grid: RequestedGrid | None = None
    schema_version: str = '1.0'


@dataclass(frozen=True, slots=True)
class RecordedSignal:
    signal_id: str
    operation: str
    kind: str
    value_type: str
    canonical_path: tuple[str, ...]
    aliases: tuple[tuple[str, ...], ...]
    source_locations: tuple[SourceSpan, ...]


@dataclass(frozen=True, slots=True)
class EventRecordingBinding:
    signal_id: str
    target: str


@dataclass(frozen=True, slots=True)
class BridgeRecordingBinding:
    signal_id: str
    bridge_id: str
    direction: str


@dataclass(frozen=True, slots=True)
class PreparedRecording:
    plan: ValidatedProbePlan
    policy: RecordingPolicy
    signals: tuple[RecordedSignal, ...]
    event_bindings: tuple[EventRecordingBinding, ...]
    bridge_bindings: tuple[BridgeRecordingBinding, ...]
    analog_bindings: tuple
    fingerprint: str


@dataclass(frozen=True, slots=True)
class Observation:
    sequence: int
    signal_id: str
    operation: str
    acquisition: str
    value_type: str
    initialized: bool
    value: int | float | None
    tick: int | None = None
    physical_time: Fraction | None = None
    native_time_hex: str | None = None
    requested_time: Fraction | None = None
    delta: int | None = None
    phase: str | None = None
    source_sequence: int | None = None
    references: tuple[tuple[str, str | int], ...] = ()


@dataclass(frozen=True, slots=True)
class RecordingMetadata:
    signals: tuple[RecordedSignal, ...]
    plan: ValidatedProbePlan
    policy: RecordingPolicy
    provenance: tuple[tuple[str, str], ...]
    stream_path: str
    stream_sha256: str
    total_count: int
    counts: tuple[tuple[str, str, int], ...]
    tick_period: Fraction | None = None
    capture_evidence: tuple[tuple[str, str], ...] = ()
    status: str = 'completed'
    schema_version: str = '1.0'
