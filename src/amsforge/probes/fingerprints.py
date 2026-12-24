# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Explicit probe-relevant semantic extraction, separate from IR encoding."""
from .canonical import canonical_bytes,semantic_digest
from .inventory import get_signal_inventory
from .model import ProbeRequest
from .selectors import parse_selector


def normalized_requests(requests):
    unique={}
    for request in requests:
        selector=parse_selector(request.selector) if isinstance(request.selector,str) else request.selector
        item=ProbeRequest(selector,request.operation)
        unique[canonical_bytes(item)]=item
    return tuple(unique[k] for k in sorted(unique))


def elaboration_fingerprint(context) -> str:
    inventory=get_signal_inventory(context)
    signals=tuple((s.id,s.entity_key,s.canonical_path,s.aliases,
                   tuple((p.path,p.direction) for p in s.port_refs),s.metadata) for s in inventory.signals)
    representatives=dict(context.design.canonical_symbols)
    parameters=tuple(sorted((representatives[d.name],d.value_type.value,d.initializer.literal_value)
                            for d in context.module.declarations if d.kind=='parameter'))
    bridge_records=tuple(sorted((b.id,b.direction,b.channel,b.quantity,b.threshold,b.hysteresis,b.edge_direction,b.value_map)
                                for b in context.module.bridges))
    return semantic_digest('elaboration',(signals,parameters,bridge_records))


def plan_semantics(plan):
    return (normalized_requests(plan.requests),
            tuple((p.signal_id,p.entity_key,p.operation,p.selected_aliases) for p in plan.probes),
            plan.bindings,plan.capabilities,plan.elaboration_fingerprint,plan.backend_fingerprint,
            plan.registry_fingerprint,plan.normalization_version)


def plan_fingerprint(plan) -> str:
    return semantic_digest('validated-plan',plan_semantics(plan))
