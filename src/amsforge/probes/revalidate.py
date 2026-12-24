# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Fresh static validation and deterministic material-change classification."""
from dataclasses import replace
from .canonical import canonical_bytes,semantic_digest
from .fingerprints import normalized_requests,plan_semantics
from .model import ChangeClassification,PendingProbePlan,ProbeConfig,ValidationResult
from .selectors import render_selector
from .validate import validate_probes


def classify_changes(previous, candidate):
    changes=[]
    ids=tuple(sorted({p.signal_id for p in (*previous.probes,*candidate.probes)}))
    def policy(plan):return tuple((render_selector(r.selector),r.operation) for r in normalized_requests(plan.requests))
    a,b=policy(previous),policy(candidate)
    if a!=b:changes.append(ChangeClassification('selector_policy_changed',a,b,ids,'FUTURE_SELECTION_SCOPE_CHANGED'))
    def entries(plan):
        result={}
        for probe in plan.probes:result.setdefault(probe.entity_key,set()).add(probe.operation)
        return result
    old,new=entries(previous),entries(candidate)
    for key in sorted(old.keys()|new.keys(),key=canonical_bytes):
        a,b=tuple(sorted(old.get(key,()))),tuple(sorted(new.get(key,())))
        if a==b:continue
        affected=tuple(sorted(p.signal_id for p in (*previous.probes,*candidate.probes) if p.entity_key==key))
        change_type='signals_added' if not a else 'signals_removed' if not b else 'probe_operation_changed'
        changes.append(ChangeClassification(change_type,(key,a) if a else (), (key,b) if b else (),tuple(sorted(set(affected))),'OBSERVATION_SET_CHANGED'))
    def bindings(plan):return tuple(sorted(((b.signal_id,b.operation,b.backend,b.role,b.key) for b in plan.bindings),key=canonical_bytes))
    a,b=bindings(previous),bindings(candidate)
    if a!=b:changes.append(ChangeClassification('backend_binding_changed',a,b,ids,'BACKEND_BINDING_CHANGED'))
    return tuple(sorted(changes,key=canonical_bytes))


def change_token(previous,candidate,changes):
    return semantic_digest('whole-plan-approval',(plan_semantics(previous),plan_semantics(candidate),changes))


def revalidate_probe_plan(context, previous, *, config=None, registry, environment) -> ValidationResult:
    config=config if config is not None else ProbeConfig(previous.requests)
    result=validate_probes(context,config,registry=registry,environment=environment)
    if result.status!='valid':return replace(result,revalidated=True)
    candidate=result.probe_plan
    changes=classify_changes(previous,candidate)
    if not changes:return replace(result,revalidated=True)
    pending=PendingProbePlan(previous,candidate,changes,change_token(previous,candidate,changes))
    return ValidationResult('approval_required',pending_plan=pending,revalidated=True)
