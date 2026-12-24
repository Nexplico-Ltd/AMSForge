# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from dataclasses import replace
from amsforge.runtime import EventSession


def test_public_recording_and_export_contract(tmp_path,make_context):
    from amsforge.probes.recording import RecordingPolicy,RequestedGrid,RecordingReader,prepare_recording,export_recording
    from tests.probes.test_recording_reader import make_recording
    directory,metadata=make_recording(tmp_path,make_context)
    assert isinstance(metadata.policy,RecordingPolicy)
    assert callable(prepare_recording) and RequestedGrid is not None
    export_recording(directory,tmp_path/'csv',format='csv')
    assert len(list(RecordingReader(directory).iter_observations()))==2
    assert (tmp_path/'csv/observations.csv').exists()


def test_public_selection_approval_and_passive_event_execution(make_context):
    from amsforge.probes import (
        ProbeConfig, ProbeRequest, HierarchicalSelector, Identifier,
        get_signal_inventory, build_probe_environment, standard_operations,
        validate_probes, render_probe_artifact, read_probe_artifact,
        revalidate_probe_plan, approval_token, accept_probe_change,
        apply_probe_approval, check_probe_plan,
    )
    context=make_context()
    baseline=EventSession(context.module)
    observed=EventSession(context.module)
    before=observed.snapshot()
    inventory=get_signal_inventory(context)
    assert len(inventory.signals)==1
    options={'registry':standard_operations(),'environment':build_probe_environment(context,deck_bytes=None)}
    string=ProbeConfig((ProbeRequest('top.x','event_value'),))
    typed=replace(string,probes=(ProbeRequest(HierarchicalSelector((Identifier('top'),Identifier('x'))),'event_value'),))
    result=validate_probes(context,string,**options)
    assert result.status=='valid'
    assert validate_probes(context,typed,**options).probe_plan.fingerprint==result.probe_plan.fingerprint
    saved=read_probe_artifact(render_probe_artifact(result.probe_plan).encode(),artifact_kind='validated-plan')
    changed=ProbeConfig((ProbeRequest('top.*','event_value'),))
    pending=revalidate_probe_plan(context,saved,config=changed,**options).pending_plan
    record=accept_probe_change(pending,token=approval_token(pending))
    approved=apply_probe_approval(pending,record).probe_plan
    assert check_probe_plan(context,approved,**options).status=='valid'
    assert observed.snapshot()==before
    baseline.run_through(0);observed.run_through(0)
    assert observed.snapshot()==baseline.snapshot()
