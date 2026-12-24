# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import json
import pytest
from tests.integration.cp_pll_containers import prepare


@pytest.mark.parametrize('launcher',('docker','podman'))
def test_project_probe_recording_equivalence(launcher,tmp_path):
    container=prepare(launcher,tmp_path)
    base='/workspace/tests/integration/fixtures/sampled_project'
    root=container.artifacts
    config={'schema_version':'1.0','probes':[
        {'select':'sampled_project.clk','operation':'event_value'},
        {'select':'sampled_project.p','operation':'voltage'}]}
    (root/'probes.json').write_text(json.dumps(config))
    common=['--project',base+'.json','--bridges',base+'.bridges.json','--testbench',base+'.cir']
    result=container.command(['probe','validate',*common,'--config','/artifacts/probes.json','--output','/artifacts/plan.json'])
    assert result.returncode==0,result.stdout+result.stderr
    outputs=[]
    for name,policy in [('baseline',None),('accepted',{'accepted_analog_samples':True}),
                         ('requested',{'accepted_analog_samples':True,'requested_times':['0','0.0000000001','0.0000000005']})]:
        command=['simulate',*common,'--cosim-backend','python','--event-engine','python','--until-tick','500000','--output-dir',f'/artifacts/{name}']
        if policy is not None:
            (root/f'{name}.json').write_text(json.dumps({'schema_version':'1.0',**policy}))
            command.extend(['--probe-plan','/artifacts/plan.json','--recording-policy',f'/artifacts/{name}.json'])
        result=container.command(command)
        assert result.returncode==0,result.stdout+result.stderr
        outputs.append(root/name)
    for output in outputs[1:2]:
        for name in ('events.ndjson','assignments.ndjson','state.json'):
            assert (output/name).read_bytes()==(outputs[0]/name).read_bytes(),name
    assert (outputs[2]/'events.ndjson').read_bytes()==(outputs[0]/'events.ndjson').read_bytes()
    baseline=[json.loads(line) for line in (outputs[0]/'assignments.ndjson').read_text().splitlines()]
    requested_assignments=[json.loads(line) for line in (outputs[2]/'assignments.ndjson').read_text().splitlines()]
    assert len(baseline)==len(requested_assignments)
    for before,after in zip(baseline,requested_assignments):
        if before.get('statement_id')=='sampled-real':
            assert abs(before['value']-after['value'])<=1e-9+1e-6*abs(before['value'])
            before,after={k:v for k,v in before.items() if k!='value'},{k:v for k,v in after.items() if k!='value'}
        assert before==after
    baseline_state=json.loads((outputs[0]/'state.json').read_text())
    requested_state=json.loads((outputs[2]/'state.json').read_text())
    for before,after in zip(baseline_state['declarations'],requested_state['declarations']):
        if before['name']=='control_sample':
            assert abs(before['value']-after['value'])<=1e-9+1e-6*abs(before['value'])
            before,after={k:v for k,v in before.items() if k!='value'},{k:v for k,v in after.items() if k!='value'}
        assert before==after
    from amsforge.probes.recording import RecordingReader
    for output in outputs[1:]:
        rows=list(RecordingReader(output).iter_observations())
        accepted=[row for row in rows if row.acquisition=='accepted_analog']
        assert accepted and all(row.native_time_hex is not None for row in accepted)
        # The existing fixture's 1.8 V operating point uses its vntol/reltol policy.
        assert all(abs(row.value-1.8)<=1e-9+1e-6*1.8 for row in accepted)
    requested=[row for row in rows if row.acquisition=='requested_analog']
    assert len(requested)==3 and requested[0].requested_time==0
    assert requested[-1].requested_time.numerator==1 and requested[-1].requested_time.denominator==2000000000
    # Each supervised project owns one native worker process and circuit type.
    for test in ('test_recorded_rc_snapshots_preserve_physical_values',
                 'test_recorded_model_output_preserves_source_cross_and_discontinuity'):
        result=container.command(['/opt/amsforge/venv/bin/python','-B','-m','pytest','-q','-p','no:cacheprovider',
            '--basetemp=/artifacts/physical-'+test,
            '/workspace/tests/backend/test_probe_recording_physical.py::'+test],entrypoint='env')
        assert result.returncode==0,result.stdout+result.stderr
