# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Deterministic alias expansion and aggregate selection diagnostics."""
from .canonical import canonical_bytes
from .model import ProbeConfig,ProbeRequest,ProbeDiagnostic,ResolvedProbe,SelectionSource,SignalInventory
from .operations import FrozenOperationRegistry
from .selectors import HierarchicalSelector,parse_selector,render_selector,selector_matches


def sorted_diagnostics(errors):
    return tuple(sorted(errors,key=lambda e:(e.code,e.selector,e.signal_id,canonical_bytes(e.source_location),e.message)))


def resolve_probes(inventory: SignalInventory, config: ProbeConfig, registry: FrozenOperationRegistry):
    errors=[]; matches={}
    if not isinstance(config,ProbeConfig) or config.schema_version!='1.0' or type(config.probes) is not tuple or not config.probes:
        return (), (ProbeDiagnostic('PROBE_CONFIG','expected schema 1.0 and nonempty probe requests'),)
    for request in config.probes:
        if not isinstance(request,ProbeRequest):
            errors.append(ProbeDiagnostic('PROBE_CONFIG','typed probe request required'))
            continue
        original=(request.selector if isinstance(request.selector,str) else
                  render_selector(request.selector) if isinstance(request.selector,HierarchicalSelector) else '')
        def error(code,message,sid=''):
            errors.append(ProbeDiagnostic(code,message,original,sid,request.source_location,'Correct this probe request.'))
        try:
            selector=parse_selector(request.selector) if isinstance(request.selector,str) else request.selector
            if not isinstance(selector,HierarchicalSelector): raise ValueError('typed selector required')
        except ValueError as exc:
            error('PROBE_SELECTOR_SYNTAX',str(exc));continue
        operation=registry.get(request.operation)
        if operation is None:
            error('PROBE_UNKNOWN_OPERATION','unregistered probe operation');continue
        if operation.parameters:
            error('PROBE_OPERATION_PARAMETERS','operation requires parameters not supported by configuration 1.0');continue
        found=False
        for entry in inventory.signals:
            paths=tuple(p for p in (entry.canonical_path,*entry.aliases) if selector_matches(selector,p))
            if not paths:continue
            found=True
            if entry.kind not in operation.kinds:
                error('PROBE_OPERATION_KIND','operation is unavailable for this signal kind',entry.id);continue
            key=(entry.id,request.operation)
            data=matches.setdefault(key,(entry,set(),[]))
            data[1].update(paths)
            for path in paths:
                source=SelectionSource(original,selector,path,entry.id,request.operation,request.source_location)
                if source not in data[2]:data[2].append(source)
        if not found:
            error('PROBE_NO_MATCH' if selector.is_glob else 'PROBE_NOT_FOUND','selector matches no signal')
    probes=tuple(ResolvedProbe(sid,data[0].entity_key,operation,tuple(sorted(data[1])),
                              tuple(sorted(data[2],key=canonical_bytes)))
                 for (sid,operation),data in sorted(matches.items()))
    return probes,sorted_diagnostics(errors)
