# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Accepted source cross events, independent of binary bridge encoding."""
from dataclasses import dataclass
from fractions import Fraction
import math
from amsforge.frontend.source import SourceSpan
from .cosim_contracts import CosimError


@dataclass(frozen=True, slots=True)
class CrossBinding:
    id: str
    body_id: str
    direction: int
    span: SourceSpan


@dataclass(frozen=True, slots=True)
class CrossNotification:
    monitor_id: str
    direction: int
    observation_id: int


class CrossSignState:
    """Preserve the last strict side through accepted zero observations."""
    def __init__(self, direction: int):
        if type(direction) is not int or direction not in (-1,0,1):
            raise CosimError('invalid cross monitor direction')
        self.direction=direction
        self._side=None
        self._initialized=False

    @staticmethod
    def _sign(value):
        if type(value) not in (int,float) or not math.isfinite(value):
            raise CosimError('cross observation must be finite numeric state')
        return 1 if value>0 else -1 if value<0 else None

    def initialize(self,value: float) -> None:
        if self._initialized:
            raise CosimError('cross monitor is already initialized')
        self._side=self._sign(value)
        self._initialized=True

    def accept(self,value: float) -> int | None:
        if not self._initialized:
            raise CosimError('cross monitor lacks an accepted baseline')
        side=self._sign(value)
        if side is None:return None
        previous=self._side
        self._side=side
        if previous is None or previous==side:return None
        return side if self.direction in (0,side) else None


def validate_cross_batch(arrival,bindings: tuple[CrossBinding,...]) -> tuple[CrossNotification,...]:
    if not isinstance(arrival.time,Fraction) or arrival.time<0:
        raise CosimError('cross arrival requires exact nonnegative time')
    if not isinstance(bindings,tuple):raise CosimError('cross bindings must be immutable')
    known={}
    for b in bindings:
        if (not isinstance(b,CrossBinding) or not isinstance(b.id,str) or not b.id
            or b.id in known or not isinstance(b.body_id,str) or not b.body_id
            or type(b.direction) is not int or b.direction not in (-1,0,1)
            or not isinstance(b.span,SourceSpan)):
            raise CosimError('invalid cross binding',time=arrival.time)
        known[b.id]=b
    seen={}
    for n in arrival.cross_notifications:
        if not isinstance(n,CrossNotification) or not isinstance(n.monitor_id,str) or n.monitor_id not in known:
            raise CosimError('unknown or invalid cross notification',time=arrival.time)
        b=known[n.monitor_id]
        if (n.monitor_id in seen or type(n.direction) is not int or n.direction not in (-1,1)
            or b.direction not in (0,n.direction) or type(n.observation_id) is not int or n.observation_id<=0):
            raise CosimError('invalid or duplicate cross notification',time=arrival.time,span=b.span)
        if arrival.time==0:raise CosimError('cross cannot fire at time zero',time=arrival.time,span=b.span)
        seen[n.monitor_id]=n
    return tuple(seen[b.id] for b in bindings if b.id in seen)
