# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Immutable ngspice-specific configuration for co-simulation bridges."""

from dataclasses import dataclass
from fractions import Fraction
import math
from pathlib import Path
from typing import Literal
from .solver_profile import NgspiceSolverPrecision
from amsforge.frontend.source import SourceSpan


EdgeDirection = Literal["rising", "falling", "both"]
SourceKind = Literal["voltage", "current"]


def _finite_real(value: object, field: str) -> float:
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError(f"{field} must be a finite real number")
    return float(value)


@dataclass(frozen=True, slots=True)
class NgspiceA2DConfig:
    """Map an observed ngspice node threshold to one binary bridge."""

    bridge_id: str
    node: str
    threshold_volts: float
    hysteresis_volts: float = 0.0
    edge_direction: EdgeDirection = "both"
    observation: str = "capacitor_state"

    def __post_init__(self) -> None:
        if not isinstance(self.bridge_id, str) or not self.bridge_id:
            raise ValueError("A2D bridge_id must be a nonempty string")
        if not isinstance(self.node, str) or not self.node:
            raise ValueError("A2D node must be a nonempty string")
        object.__setattr__(
            self, "threshold_volts", _finite_real(self.threshold_volts, "threshold_volts"),
        )
        hysteresis = _finite_real(self.hysteresis_volts, "hysteresis_volts")
        if hysteresis < 0:
            raise ValueError("hysteresis_volts must be nonnegative")
        object.__setattr__(self, "hysteresis_volts", hysteresis)
        if self.observation not in {"capacitor_state","ideal_source","model_output"}:
            raise ValueError("unsupported A2D observation mode")
        if self.edge_direction not in ("rising", "falling", "both"):
            raise ValueError("edge_direction must be rising, falling, or both")


@dataclass(frozen=True, slots=True)
class NgspiceD2AChannel:
    """Identify one ngspice EXTERNAL source controlled by a D2A bridge."""

    channel: str
    source_name: str
    source_kind: SourceKind

    def __post_init__(self) -> None:
        if not isinstance(self.channel, str) or not self.channel:
            raise ValueError("D2A channel must be a nonempty string")
        if not isinstance(self.source_name, str) or not self.source_name:
            raise ValueError("D2A source_name must be a nonempty string")
        if self.source_kind not in ("voltage", "current"):
            raise ValueError("source_kind must be voltage or current")


@dataclass(frozen=True, slots=True)
class NgspiceSampledRealChannel:
    """Identify one retained voltage observation endpoint."""
    channel: str
    node: str

    def __post_init__(self):
        if any(not isinstance(value,str) or not value for value in (self.channel,self.node)):
            raise ValueError("sampled-real channel and node must be nonempty strings")


@dataclass(frozen=True, slots=True)
class NgspiceCrossConfig:
    """One source descriptor bound to a proven model voltage output."""
    monitor_id: str
    node: str
    threshold: float
    direction: int
    body_id: str
    span: SourceSpan

    def __post_init__(self):
        if any(type(v) is not str or not v or '\x00' in v for v in (self.monitor_id,self.node,self.body_id)):
            raise ValueError('invalid source cross identity')
        object.__setattr__(self,'threshold',_finite_real(self.threshold,'cross threshold'))
        if type(self.direction) is not int or self.direction not in (-1,0,1):
            raise ValueError('invalid source cross direction')
        if not isinstance(self.span,SourceSpan):raise TypeError('cross source span required')


@dataclass(frozen=True, slots=True)
class NgspiceCosimConfig:
    """Backend settings that do not belong in the generic bridge contract."""

    a2d: tuple[NgspiceA2DConfig, ...]
    d2a: tuple[NgspiceD2AChannel, ...]
    max_step_seconds: Fraction
    wall_timeout_seconds: float
    library_path: Path | None = None
    sampled_real: tuple[NgspiceSampledRealChannel, ...] = ()
    capacitor_state_nodes: tuple[str, ...] = ()
    model_output_nodes: tuple[str, ...] = ()
    model_input_nodes: tuple[str, ...] = ()
    solver_precision: NgspiceSolverPrecision | None = None
    cross: tuple[NgspiceCrossConfig, ...] = ()

    def __post_init__(self) -> None:
        from .source_cross import SourceCrossMonitorSet
        SourceCrossMonitorSet(self.cross)
        if self.solver_precision is not None and not isinstance(self.solver_precision, NgspiceSolverPrecision):
            raise TypeError('solver_precision must be NgspiceSolverPrecision or None')
        for field in ('model_output_nodes','model_input_nodes'):
            items=tuple(getattr(self,field))
            if any(not isinstance(n,str) or not n for n in items) or len(set(items))!=len(items):
                raise ValueError('model observation proof requires distinct nonempty node names')
            object.__setattr__(self,field,items)
        nodes=tuple(self.capacitor_state_nodes)
        if any(not isinstance(n,str) or not n for n in nodes):
            raise ValueError("capacitor-state nodes must be nonempty strings")
        object.__setattr__(self,"capacitor_state_nodes",nodes)
        sampled=tuple(self.sampled_real)
        if not all(isinstance(s,NgspiceSampledRealChannel) for s in sampled):
            raise TypeError("sampled_real must contain observation endpoints")
        if len({s.channel for s in sampled})!=len(sampled):
            raise ValueError("duplicate sampled-real channel")
        object.__setattr__(self,"sampled_real",sampled)
        a2d = tuple(self.a2d)
        d2a = tuple(self.d2a)
        if not all(isinstance(item, NgspiceA2DConfig) for item in a2d):
            raise TypeError("a2d must contain NgspiceA2DConfig values")
        if not all(isinstance(item, NgspiceD2AChannel) for item in d2a):
            raise TypeError("d2a must contain NgspiceD2AChannel values")
        object.__setattr__(self, "a2d", a2d)
        object.__setattr__(self, "d2a", d2a)

        bridge_ids = [item.bridge_id for item in a2d]
        if len(bridge_ids) != len(set(bridge_ids)):
            raise ValueError("duplicate A2D bridge id")
        channels = [item.channel for item in d2a]
        if len(channels) != len(set(channels)):
            raise ValueError("duplicate D2A channel")
        sources = [item.source_name for item in d2a]
        if len(sources) != len(set(sources)):
            raise ValueError("duplicate D2A source name")

        if isinstance(self.max_step_seconds, bool) or not isinstance(
            self.max_step_seconds, (int, Fraction),
        ):
            raise TypeError("max_step_seconds must be an exact integer or Fraction")
        max_step = Fraction(self.max_step_seconds)
        if max_step <= 0:
            raise ValueError("max_step_seconds must be positive")
        object.__setattr__(self, "max_step_seconds", max_step)

        timeout = _finite_real(self.wall_timeout_seconds, "wall_timeout_seconds")
        if timeout <= 0:
            raise ValueError("wall_timeout_seconds must be positive")
        object.__setattr__(self, "wall_timeout_seconds", timeout)

        if self.library_path is not None:
            if not isinstance(self.library_path, (str, Path)) or not str(self.library_path):
                raise ValueError("library_path must be a nonempty path or None")
            object.__setattr__(self, "library_path", Path(self.library_path))


class A2DSchmittState:
    """Track one configured analog comparator and its binary output state."""

    def __init__(self, config: NgspiceA2DConfig) -> None:
        if not isinstance(config, NgspiceA2DConfig):
            raise TypeError("config must be an NgspiceA2DConfig")
        self.config = config
        self._value: int | None = None

    @staticmethod
    def _sample(value: object) -> float:
        return _finite_real(value, "A2D sample")

    def initialize(self, value: float) -> int:
        sample = self._sample(value)
        self._value = int(sample >= self.config.threshold_volts)
        return self._value

    def observe(self, value: float) -> int | None:
        sample = self._sample(value)
        if self._value is None:
            raise RuntimeError("A2D state must be initialized before observing samples")

        if self.config.hysteresis_volts == 0:
            next_value = int(sample >= self.config.threshold_volts)
        elif self._value == 0:
            high_trip = self.config.threshold_volts + self.config.hysteresis_volts / 2
            next_value = 1 if sample >= high_trip else 0
        else:
            low_trip = self.config.threshold_volts - self.config.hysteresis_volts / 2
            next_value = 0 if sample <= low_trip else 1

        if next_value == self._value:
            return None

        self._value = next_value
        if next_value == 1 and self.config.edge_direction == "falling":
            return None
        if next_value == 0 and self.config.edge_direction == "rising":
            return None
        return next_value
