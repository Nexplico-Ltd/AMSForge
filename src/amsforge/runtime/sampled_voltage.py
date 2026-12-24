# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Backend-neutral held real-voltage observations at analog arrivals."""
from dataclasses import dataclass
from fractions import Fraction
import math
from typing import Protocol
from amsforge.frontend.source import SourceSpan
from .cosim_contracts import CosimError


@dataclass(frozen=True,slots=True)
class SampledRealBinding:
    id: str
    target: str
    channel: str
    span: SourceSpan | None = None


@dataclass(frozen=True,slots=True)
class SampledRealValue:
    bridge_id: str
    value: float


class SamplingAdapter(Protocol):
    def configure_samples(self,bindings: tuple[SampledRealBinding,...]) -> None: ...
    def sample_at(self,time: Fraction) -> tuple[SampledRealValue,...]: ...


def validated_samples(bindings,values,time):
    """Validate an entire coherent batch before any state is committed."""
    known={b.id:b for b in bindings}
    samples={}
    if not isinstance(values,tuple):
        raise CosimError('sample batch must be an immutable tuple',time=time)
    for sample in values:
        if not isinstance(sample,SampledRealValue) or not isinstance(sample.bridge_id,str) or sample.bridge_id not in known:
            raise CosimError('unknown or invalid sampled-real bridge',time=time)
        if sample.bridge_id in samples:
            raise CosimError('duplicate sampled-real bridge',time=time,bridge_ids=(sample.bridge_id,))
        if type(sample.value) is not float or not math.isfinite(sample.value):
            raise CosimError('sampled-real value must be finite binary64',time=time,bridge_ids=(sample.bridge_id,))
        samples[sample.bridge_id]=sample.value
    if set(samples)!=set(known):
        raise CosimError('adapter omitted sampled-real values',time=time,
                         bridge_ids=tuple(b.id for b in bindings if b.id not in samples))
    return tuple((b,samples[b.id]) for b in bindings)
