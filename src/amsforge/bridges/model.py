# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Immutable semantic bridge definitions and execution configuration."""
from dataclasses import dataclass
from fractions import Fraction


@dataclass(frozen=True, slots=True)
class BridgeSpec:
    id: str
    direction: str
    symbol: str
    channel: str
    quantity: str
    threshold: float | None = None
    hysteresis: float = 0.0
    edge_direction: str = 'both'
    value_map: tuple[tuple[int | float, int | float], ...] = ()
    config_path: str = ''
    pointer: str = ''


@dataclass(frozen=True, slots=True)
class BackendEndpoint:
    channel: str
    node: str | None = None
    source_name: str | None = None
    source_kind: str | None = None
    observation: str = "capacitor_state"


@dataclass(frozen=True, slots=True)
class CrossEndpoint:
    target: str
    node: str
    observation: str


@dataclass(frozen=True, slots=True)
class BridgeConfiguration:
    module: str
    bridges: tuple[BridgeSpec, ...]
    tick_period_seconds: Fraction
    event_time_tolerance_seconds: Fraction
    max_same_time_iterations: int
    max_events_per_time: int
    a2d_endpoints: tuple[BackendEndpoint, ...]
    d2a_endpoints: tuple[BackendEndpoint, ...]
    max_step_seconds: Fraction
    wall_timeout_seconds: float
    sampled_real_endpoints: tuple[BackendEndpoint, ...] = ()
    schema_version: str = "1.0"
    settle_d2a_before_a2d: bool = False
    cdr_observations: bool = False
    cross_endpoints: tuple[CrossEndpoint, ...] = ()
