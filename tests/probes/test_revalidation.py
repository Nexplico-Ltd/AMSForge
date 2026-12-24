# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from dataclasses import replace
from amsforge.probes.model import ProbeConfig,ProbeRequest
from .test_validation import validated


def revalidate(context,plan,config=None):
    from amsforge.probes.revalidate import revalidate_probe_plan
    from amsforge.probes.operations import standard_operations
    from amsforge.probes.capability import build_probe_environment
    return revalidate_probe_plan(context,plan,config=config,registry=standard_operations(),environment=build_probe_environment(context,deck_bytes=None))


def test_no_effect_parameter_change_revalidates_automatically(make_context):
    first=make_context('module top; parameter integer p=1; integer x; initial x=p; endmodule')
    second=make_context('module top; parameter integer p=2; integer x; initial x=p; endmodule')
    plan=validated(first).probe_plan
    result=revalidate(second,plan)
    assert result.status=='valid' and result.revalidated
    assert result.probe_plan.elaboration_fingerprint!=plan.elaboration_fingerprint
    assert revalidate(second,replace(plan,normalization_version='legacy')).status=='valid'


def test_glob_expansion_and_selection_policy_changes_require_approval(make_context):
    plan=validated(make_context(),(ProbeRequest('top.*','event_value'),)).probe_plan
    larger=make_context('module top; integer x=0,y=0; initial begin x=1;y=2;end endmodule')
    result=revalidate(larger,plan)
    assert result.status=='approval_required' and result.probe_plan is None
    assert any(c.change_type=='signals_added' for c in result.pending_plan.changes)
    assert len(result.pending_plan.approval_token)==64
    policy=revalidate(make_context(),plan,ProbeConfig((ProbeRequest('top.x','event_value'),)))
    assert policy.status=='approval_required'
    assert any(c.change_type=='selector_policy_changed' for c in policy.pending_plan.changes)


def test_removed_signal_and_unsupported_capability_fail(make_context):
    plan=validated(make_context()).probe_plan
    result=revalidate(make_context('module top; integer y; initial y=1; endmodule'),plan)
    assert result.status=='invalid' and result.pending_plan is None
    assert result.diagnostics[0].code=='PROBE_NOT_FOUND'


def test_change_classification_operations_and_bindings(make_context):
    from amsforge.probes.revalidate import classify_changes
    plan=validated(make_context()).probe_plan
    changed=replace(plan,bindings=(replace(plan.bindings[0],key=('different',)),))
    assert any(c.change_type=='backend_binding_changed' for c in classify_changes(plan,changed))
    changed=replace(plan,probes=(replace(plan.probes[0],operation='other'),))
    assert any(c.change_type=='probe_operation_changed' for c in classify_changes(plan,changed))
