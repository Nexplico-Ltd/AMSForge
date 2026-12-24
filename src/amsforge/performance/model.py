# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Immutable measurement interchange records."""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Scenario:
    id: str
    family: str
    horizon: int
    delay: int
    probes: int


@dataclass(frozen=True)
class BenchmarkConfig:
    scenarios: tuple[Scenario, ...]
    warmups: int = 1
    repetitions: int = 5
    sample_interval_seconds: float = .01
    timeout_seconds: float = 120.


@dataclass(frozen=True)
class MeasurementRequest:
    mode: str
    trial_id: str
    namespace: str = 'telemetry'


@dataclass(frozen=True)
class Metric:
    value: int | float | None
    unit: str
    method: str
    scope: str
    availability: str
    reason: str | None = None


@dataclass(frozen=True)
class TrialRecord:
    id: str
    scenario_id: str
    mode: str
    repetition: int
    warmup: bool
    status: str
    exit_code: int | None
    metrics: dict[str, Metric]
    provenance: dict[str, object] = field(default_factory=dict)
    artifacts: dict[str, object] = field(default_factory=dict)
