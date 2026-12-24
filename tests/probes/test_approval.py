# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from dataclasses import replace
import pytest
from amsforge.probes.model import ProbeRequest
from .test_validation import validated
from .test_revalidation import revalidate


def proposal(make_context):
    old=validated(make_context(),(ProbeRequest('top.*','event_value'),)).probe_plan
    context=make_context('module top; integer x=0,y=0; initial begin x=1;y=2;end endmodule')
    return context,revalidate(context,old).pending_plan


def test_explicit_content_bound_approval_and_roundtrip(make_context):
    from amsforge.probes.approval import approval_token,accept_probe_change,apply_probe_approval
    from amsforge.probes.codec import render_probe_artifact,read_probe_artifact
    context,pending=proposal(make_context)
    token=approval_token(pending)
    assert token==pending.approval_token
    with pytest.raises(ValueError):accept_probe_change(pending,token='0'*64)
    record=accept_probe_change(pending,token=token)
    assert record.accepted
    for kind,value in [('approval-record',record),('pending-plan',pending)]:
        assert read_probe_artifact(render_probe_artifact(value).encode(),artifact_kind=kind)==value
    assert apply_probe_approval(pending,record).status=='valid'
    assert apply_probe_approval(pending,replace(record,accepted=False)).status=='invalid'
    assert apply_probe_approval(pending,replace(record,digest='0'*64)).status=='invalid'
    stale=replace(pending,candidate=replace(pending.candidate,backend_fingerprint='0'*64))
    assert apply_probe_approval(stale,record).status=='invalid'


def test_saved_plan_reconstruction_rejects_edited_capabilities(make_context):
    from amsforge.probes.approval import check_probe_plan
    from amsforge.probes.fingerprints import plan_fingerprint
    from amsforge.probes.operations import standard_operations
    from amsforge.probes.capability import build_probe_environment
    context=make_context();plan=validated(context).probe_plan
    forged=replace(plan,bindings=(replace(plan.bindings[0],key=('edited',)),),capabilities=())
    forged=replace(forged,fingerprint=plan_fingerprint(forged))
    env=build_probe_environment(context,deck_bytes=None)
    result=check_probe_plan(context,forged,registry=standard_operations(),environment=env)
    assert result.status=='invalid' and result.diagnostics[0].code=='PROBE_PLAN_CONTENT'
    assert check_probe_plan(context,plan,registry=standard_operations(),environment=env).status=='valid'


def test_approval_reuse_requires_current_matching_diff(make_context):
    from amsforge.probes.approval import check_probe_plan,accept_probe_change
    from amsforge.probes.operations import standard_operations
    from amsforge.probes.capability import build_probe_environment
    context,pending=proposal(make_context)
    record=accept_probe_change(pending,token=pending.approval_token)
    args={'registry':standard_operations(),'environment':build_probe_environment(context,deck_bytes=None)}
    assert check_probe_plan(context,pending.previous,approvals=(record,),**args).status=='valid'
    other=make_context('module top; integer x=0,y=0,z=0; initial begin x=1;y=2;z=3;end endmodule')
    result=check_probe_plan(other,pending.previous,approvals=(record,),registry=standard_operations(),environment=build_probe_environment(other,deck_bytes=None))
    assert result.status=='invalid'
