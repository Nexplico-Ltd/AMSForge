# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Whole-plan explicit acceptance, content integrity, and fresh applicability checks."""
from dataclasses import fields,replace
from .canonical import canonical_bytes,semantic_digest
from .fingerprints import plan_fingerprint,plan_semantics
from .model import ApprovalRecord,PendingProbePlan,ProbeConfig,ProbeDiagnostic,ValidatedProbePlan,ValidationResult
from .revalidate import change_token,classify_changes,revalidate_probe_plan
from .validate import validate_probes


def verify_pending(pending):
    if (not isinstance(pending,PendingProbePlan) or pending.schema_version!='1.0' or not pending.changes or
        pending.changes!=classify_changes(pending.previous,pending.candidate) or
        pending.previous.fingerprint!=plan_fingerprint(pending.previous) or
        pending.candidate.fingerprint!=plan_fingerprint(pending.candidate) or
        pending.approval_token!=change_token(pending.previous,pending.candidate,pending.changes)):
        raise ValueError('pending probe proposal content mismatch')


def approval_token(pending: PendingProbePlan) -> str:
    verify_pending(pending)
    return pending.approval_token


def record_digest(record):
    return semantic_digest('approval-record',{f.name:getattr(record,f.name) for f in fields(record) if f.name!='digest'})


def verify_record(record):
    if record.schema_version!='1.0' or not record.accepted or record.digest!=record_digest(record):
        raise ValueError('approval record acceptance or integrity mismatch')


def accept_probe_change(pending: PendingProbePlan, *, token: str) -> ApprovalRecord:
    if token!=approval_token(pending):raise ValueError('approval token does not match reviewed change')
    candidate=pending.candidate
    record=ApprovalRecord(token,pending.changes,pending.previous.fingerprint,candidate.fingerprint,
                          candidate.elaboration_fingerprint,candidate.backend_fingerprint,
                          candidate.registry_fingerprint,True,'')
    return replace(record,digest=record_digest(record))


def apply_probe_approval(pending: PendingProbePlan, record: ApprovalRecord) -> ValidationResult:
    try:
        verify_pending(pending);verify_record(record)
        expected=accept_probe_change(pending,token=record.token)
        if expected!=record:raise ValueError('approval record does not bind the current whole-plan change')
    except (ValueError,TypeError,AttributeError) as exc:
        return ValidationResult('invalid',(ProbeDiagnostic('PROBE_APPROVAL',str(exc)),))
    return ValidationResult('valid',probe_plan=pending.candidate,revalidated=True)


def check_probe_plan(context, plan: ValidatedProbePlan, *, registry, environment, approvals=()) -> ValidationResult:
    if not isinstance(plan,ValidatedProbePlan) or plan.schema_version!='1.0' or plan.fingerprint!=plan_fingerprint(plan):
        return ValidationResult('invalid',(ProbeDiagnostic('PROBE_PLAN_CONTENT','A validated plan with matching content integrity is required.'),))
    fresh=validate_probes(context,ProbeConfig(plan.requests),registry=registry,environment=environment)
    if fresh.status!='valid':return replace(fresh,revalidated=True)
    candidate=fresh.probe_plan
    same_context=(plan.elaboration_fingerprint,plan.backend_fingerprint,plan.registry_fingerprint,plan.normalization_version)==(
        candidate.elaboration_fingerprint,candidate.backend_fingerprint,candidate.registry_fingerprint,candidate.normalization_version)
    if same_context and canonical_bytes(plan_semantics(plan))!=canonical_bytes(plan_semantics(candidate)):
        return ValidationResult('invalid',(ProbeDiagnostic('PROBE_PLAN_CONTENT','Saved probe content does not match freshly resolved observations.'),),revalidated=True)
    result=revalidate_probe_plan(context,plan,registry=registry,environment=environment)
    if result.status=='approval_required' and approvals:
        record=next((r for r in approvals if r.token==result.pending_plan.approval_token),None)
        if record is None:
            return ValidationResult('invalid',(ProbeDiagnostic('PROBE_APPROVAL','No supplied approval matches the current change.'),),revalidated=True)
        return apply_probe_approval(result.pending_plan,record)
    return result
