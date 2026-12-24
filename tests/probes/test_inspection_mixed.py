# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Generate mixed evidence through real runtime hooks and a deterministic adapter."""
from fractions import Fraction as F
import hashlib
import json
import os
import pytest
from amsforge.probes import ProbeConfig,ProbeRequest,build_probe_environment,standard_operations,validate_probes
from amsforge.probes.recording.prepare import prepare_recording
from amsforge.probes.recording.model import RecordingPolicy,RecordingMetadata
from amsforge.probes.recording.recorder import ProbeRecorder
from amsforge.probes.recording.sink import RecordingSink
from amsforge.probes.recording.codec import render_recording_metadata
from amsforge.runtime.observation import AnalogObservation
from amsforge.runtime.cosim import CosimCoordinator
from amsforge.runtime.physical_time import CosimConfig
from amsforge.ir.partition import partition_mixed_ir
from amsforge.ir.codec import render_ir_json
from tests.runtime.test_sampled_voltage import SamplingAdapter


@pytest.mark.parametrize('engine',['python','rust'])
def test_generated_mixed_alignment_and_requested_native_coordinates(tmp_path,mixed_context,engine):
    if engine=='rust':pytest.importorskip('amsforge_rust_runtime')
    from amsforge.probes.inspection.service import prepare_inspection
    from amsforge.probes.inspection.model import InspectionQuery
    context=mixed_context
    env=build_probe_environment(context,deck_bytes=b'N1 out af_instance\n')
    requests=ProbeConfig(tuple(ProbeRequest(path,op) for path,op in [
        ('top.clk','event_value'),('top.control_sample','event_value'),('top.sample','bridge_value'),('top.p','voltage')]))
    plan=validate_probes(context,requests,registry=standard_operations(),environment=env).probe_plan
    horizon=F(1,2000000000);period=F(1,10**15)
    policy=RecordingPolicy(True,(F(0),horizon))
    prepared=prepare_recording(context,plan,policy,environment=env,horizon=horizon)
    root=tmp_path/'mixed-run';root.mkdir();sink=RecordingSink(root);recorder=ProbeRecorder(prepared,sink)
    voltage=next(s.signal_id for s in prepared.signals if s.operation=='voltage')
    def requested(time):
        recorder.on_analog(AnalogObservation(voltage,1.8,float(time).hex(),'requested_analog',time,
            (('native_contract','raw-CKTdump-after-accept-v1'),('endpoint_policy','existing-native-roundoff-normalization'))))
    parts=partition_mixed_ir(context.module)
    coordinator=CosimCoordinator(parts.event,SamplingAdapter(),CosimConfig(period,horizon),event_engine=engine,
        a2d=parts.a2d,d2a=parts.d2a,sampled_real=parts.sampled_real,
        on_commit=recorder.on_commit,on_bridge_transfer=recorder.on_bridge_transfer,
        requested_observation_times=iter(policy.requested_times),on_requested_observation=requested)
    recorder.record_initial(coordinator.session.state,time=F(0))
    recorder.on_analog(AnalogObservation(voltage,1.8,0.0.hex(),'accepted_analog',evidence=(('native_contract','raw-CKTdump-after-accept-v1'),('native_observation',0))))
    run=coordinator.run()
    stream=root/'probe-observations.ndjson.gz';os.replace(sink.finish(),stream)
    meta=RecordingMetadata(prepared.signals,prepared.plan,policy,(('fixture','deterministic-test-adapter'),),stream.name,
        hashlib.sha256(stream.read_bytes()).hexdigest(),sink.total_count,sink.counts,tick_period=period,
        capture_evidence=(('event_commit_contract','passive-commit-v1'),('bridge_transfer_contract','passive-transfer-v1'),('native_contract','raw-CKTdump-after-accept-v1')))
    (root/'probe-recording.json').write_bytes(render_recording_metadata(meta))
    (root/'assignments.ndjson').write_bytes(run.assignments_ndjson)
    (root/'synchronization.ndjson').write_bytes(run.synchronization_ndjson)
    (root/'model.ir.json').write_text(render_ir_json(context.module))
    (root/'origin-map.json').write_text(json.dumps({'origins':json.loads(render_ir_json(context.module))['origins'],'symbols':[{'qualified':'.'.join((*a.instance_path,a.original_symbol)),'symbol':a.symbol} for a in context.design.aliases]}))
    with prepare_inspection(root,InspectionQuery(limit=None)) as inspected:
        rows=list(inspected.iter_rows())
        bridges=[r for r in rows if r.observation.acquisition=='bridge_transfer']
        assert bridges and all(r.bridge.status=='matched' for r in bridges)
        commits=[r for r in rows if r.observation.acquisition=='event_commit']
        assert commits and all(r.assignment.status=='matched' for r in commits)
        requested_rows=[r for r in rows if r.observation.acquisition=='requested_analog']
        assert [r.coordinate.value for r in requested_rows]==[F(0),horizon]
        assert requested_rows[-1].observation.native_time_hex==float(horizon).hex()
        assert requested_rows[-1].coordinate.value!=F.from_float(float(horizon))
