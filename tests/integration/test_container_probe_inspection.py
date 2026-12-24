# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Installed offline inspection of identical saved bytes in both launchers."""
import hashlib
import json
from pathlib import Path
import shutil
import pytest
from amsforge.cli import main
from tests.integration.cp_pll_containers import prepare
from tests.integration.test_project_probe_recording import inputs

_RESULTS={}


@pytest.fixture(scope='module')
def saved_inspection_run(tmp_path_factory):
    root=tmp_path_factory.mktemp('saved-inspection')
    project,plan,policy=inputs(root)
    run=root/'run'
    assert main(['simulate','--project',str(project),'--probe-plan',str(plan),'--recording-policy',str(policy),'--output-dir',str(run)])==0
    project.unlink();project.with_name('source.vams').unlink()
    return run


@pytest.mark.parametrize('launcher',('docker','podman'))
def test_installed_container_inspection_is_offline(launcher,tmp_path,saved_inspection_run):
    container=prepare(launcher,tmp_path)
    run=container.artifacts/'recorded';shutil.copytree(saved_inspection_run,run)
    before={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in run.iterdir() if p.is_file()}
    args=['probe','inspect','--run','/artifacts/recorded','--format','json','--all']
    first=container.command(args)
    assert first.returncode==0,first.stdout+first.stderr
    guard="import ctypes,subprocess,sys; deny=lambda *a,**k: (_ for _ in ()).throw(RuntimeError('native execution')); ctypes.CDLL=deny; subprocess.Popen=deny; from amsforge.cli import main; sys.exit(main(sys.argv[1:]))"
    guarded=container.command(['/opt/amsforge/venv/bin/python','-I','-c',guard,*args],entrypoint='env')
    assert guarded.returncode==0,guarded.stdout+guarded.stderr
    assert first.stdout==guarded.stdout
    data=json.loads(first.stdout)
    assert [r['observation']['value'] for r in data['timeline']]==[None,0,0,1,0]
    assert sum(r['assignment']['status']=='matched' for r in data['timeline'])==4
    for other in _RESULTS.values():assert first.stdout==other
    _RESULTS[launcher]=first.stdout
    assert before=={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in run.iterdir() if p.is_file()}


@pytest.mark.parametrize('launcher',('docker','podman'))
def test_installed_mixed_recording_inspection(launcher,tmp_path):
    container=prepare(launcher,tmp_path)
    base='/workspace/tests/integration/fixtures/sampled_project'
    common=['--project',base+'.json','--bridges',base+'.bridges.json','--testbench',base+'.cir']
    root=container.artifacts
    probes={'schema_version':'1.0','probes':[
        {'select':'sampled_project.clk','operation':'event_value'},
        {'select':'sampled_project.control_sample','operation':'event_value'},
        {'select':'sampled_project.sample','operation':'bridge_value'},
        {'select':'sampled_project.p','operation':'voltage'}]}
    (root/'probes.json').write_text(json.dumps(probes))
    (root/'policy.json').write_text(json.dumps({'schema_version':'1.0','accepted_analog_samples':True,'requested_times':['0','0.0000000001','0.0000000005']}))
    for command in [
        ['probe','validate',*common,'--config','/artifacts/probes.json','--output','/artifacts/plan.json'],
        ['simulate',*common,'--cosim-backend','python','--event-engine','python','--until-tick','500000','--probe-plan','/artifacts/plan.json','--recording-policy','/artifacts/policy.json','--output-dir','/artifacts/mixed'],
        ['probe','inspect','--run','/artifacts/mixed','--format','json','--all']]:
        result=container.command(command)
        assert result.returncode==0,result.stdout+result.stderr
    data=json.loads(result.stdout)
    rows=data['timeline']
    assert any(r['observation']['acquisition']=='accepted_analog' for r in rows)
    requested=[r for r in rows if r['observation']['acquisition']=='requested_analog']
    assert len(requested)==3 and requested[-1]['coordinate']=={'numerator':1,'denominator':2000000000}
    assert all(r['bridge']['status']=='matched' for r in rows if r['observation']['acquisition']=='bridge_transfer')
    assert all(r['assignment']['status']=='matched' for r in rows if r['observation']['acquisition']=='event_commit')
