# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Required-participant capability checks over explicit adapter providers."""
from typing import Protocol
from .canonical import semantic_digest
from .inventory import get_signal_inventory
from .model import BackendBinding,CapabilityResult,ProbeDiagnostic,ProbeEnvironment
from .resolve import sorted_diagnostics


class ProbeCapabilityProvider(Protocol):
    backend: str
    fingerprint: str

    def check_probe_capability(self,signal,operation,binding) -> CapabilityResult: ...


def build_probe_environment(context, *, deck_bytes: bytes | None) -> ProbeEnvironment:
    from amsforge.runtime.probe_capability import EventProbeCapabilities
    from amsforge.backends.ngspice.probe_capability import build_ngspice_probe_capabilities
    inventory=get_signal_inventory(context)
    event_bindings=[]
    events={s.id for s in inventory.signals if s.kind=='event_variable'}
    for signal in inventory.signals:
        if signal.kind=='event_variable':
            event_bindings.append(BackendBinding(signal.id,'event_value','event','event',signal.entity_key))
        elif signal.kind=='bridge_signal' and dict(signal.metadata)['endpoint_id'] in events:
            event_bindings.append(BackendBinding(signal.id,'bridge_value','event','event',signal.entity_key))
    event=EventProbeCapabilities(tuple(event_bindings))
    analog=build_ngspice_probe_capabilities(context,inventory,deck_bytes)
    providers=(event,analog)
    bindings=tuple(sorted((*event.bindings,*analog.bindings),key=lambda b:(b.signal_id,b.operation,b.backend)))
    fingerprint=semantic_digest('probe-environment',tuple((p.backend,p.fingerprint) for p in providers))
    return ProbeEnvironment(providers,bindings,fingerprint)


def resolve_capabilities(context, probes, registry, environment):
    signals={s.id:s for s in get_signal_inventory(context).signals}
    providers={p.backend:p for p in environment.providers}
    if len(providers)!=len(environment.providers):raise ValueError('duplicate capability provider')
    bindings=[];caps=[];errors=[]
    for probe in probes:
        signal=signals[probe.signal_id]
        operation=registry.get(probe.operation)
        for role in operation.required_roles:
            backend='event' if role=='event' else 'ngspice'
            candidates=[b for b in environment.bindings if (b.signal_id,b.operation,b.backend,b.role)==(signal.id,operation.name,backend,role)]
            provider=providers.get(backend)
            if len(candidates)!=1 or provider is None:
                capability=CapabilityResult(signal.id,operation.name,backend,False,'MISSING_PROBE_BINDING',
                    getattr(provider,'binding_error','') or 'Required backend has no unique explicit observation binding.')
            else:
                binding=candidates[0]
                capability=provider.check_probe_capability(signal,operation,binding)
                bindings.append(binding)
            caps.append(capability)
            if not capability.observable:
                errors.append(ProbeDiagnostic('PROBE_CAPABILITY',capability.message,signal_id=signal.id,
                                              source_location=signal.source_locations[0] if signal.source_locations else None,
                                              hint='Select an observation supported by all required adapters.'))
    return tuple(bindings),tuple(caps),sorted_diagnostics(errors)
