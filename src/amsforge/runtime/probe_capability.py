# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Static event-state observation declarations; no execution side effects."""
from dataclasses import dataclass
from amsforge.probes.model import BackendBinding,CapabilityResult
from amsforge.probes.canonical import semantic_digest


@dataclass(frozen=True, slots=True)
class EventProbeCapabilities:
    bindings: tuple[BackendBinding, ...]
    backend: str = 'event'

    @property
    def fingerprint(self):
        return semantic_digest('event-probe-capability-v1',self.bindings)

    def check_probe_capability(self,signal,operation,binding):
        available=binding in self.bindings and binding.signal_id==signal.id and binding.operation==operation.name
        return CapabilityResult(signal.id,operation.name,self.backend,available,
                                '' if available else 'UNSUPPORTED_EVENT_PROBE',
                                '' if available else 'No executable event state binding supports this operation.')
