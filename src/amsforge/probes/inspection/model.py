# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Immutable offline queries and evidence contracts."""
from dataclasses import dataclass
from fractions import Fraction
from amsforge.probes.recording.model import RecordedSignal


class InspectionError(ValueError):
    def __init__(self, code, message, *, artifact=None, record_index=None):
        super().__init__(message)
        self.code, self.artifact, self.record_index = code, artifact, record_index


@dataclass(frozen=True, slots=True)
class InspectionQuery:
    signal_selectors: tuple[str, ...] = ()
    start_seconds: Fraction | None = None
    stop_seconds: Fraction | None = None
    start_tick: int | None = None
    stop_tick: int | None = None
    tick_period: Fraction | None = None
    limit: int | None = 200


@dataclass(frozen=True, slots=True)
class ResolvedQuery:
    signals: tuple[RecordedSignal, ...]
    start: Fraction | None
    stop: Fraction | None
    time_unit: str
    tick_period: Fraction | None
    limit: int | None


@dataclass(frozen=True, slots=True)
class Coordinate:
    value: Fraction
    basis: str


@dataclass(frozen=True, slots=True)
class ArtifactRef:
    artifact: str
    sha256: str
    record_index: int
    line_number: int


@dataclass(frozen=True, slots=True)
class EvidenceMatch:
    status: str
    reference: ArtifactRef | None = None
    checked_fields: tuple[str, ...] = ()
    unavailable_checks: tuple[str, ...] = ()
    candidate_key: str | None = None
    candidate_count: int = 0


@dataclass(frozen=True, slots=True)
class InspectionSummary:
    schema_version: str
    inspector_version: str
    query: InspectionQuery
    resolved_query: ResolvedQuery
    metadata: object
    input_digests: tuple[tuple[str, str], ...]
    evidence_availability: tuple[tuple[str, str], ...]
    evidence_bindings: tuple[tuple[str, str], ...]
    matched_count: int
    displayed_count: int
    truncated: bool


@dataclass(frozen=True, slots=True)
class InspectionRow:
    observation: object
    coordinate: Coordinate
    assignment: EvidenceMatch
    bridge: EvidenceMatch
    same_coordinate_count: int
    order_basis: str
