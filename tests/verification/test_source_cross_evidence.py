# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Saved source-cross verification is offline and tied to captured source."""
import json
import hashlib
import pytest
from tests.integration.test_source_cross_cli import scripted_run


def test_saved_feedback_preserves_original_configuration_source_spans(tmp_path,monkeypatch):
    from amsforge.verification.source_cross import validate_saved_source_cross
    out,*_=scripted_run(tmp_path,monkeypatch,feedback=True)
    assert validate_saved_source_cross(out)['status']=='verified'


@pytest.mark.parametrize('damage',['drop_d2a','drop_analog','iteration','reorder'])
def test_saved_feedback_requires_complete_ordered_coordinator_trace(tmp_path,monkeypatch,damage):
    from amsforge.verification.source_cross import validate_saved_source_cross
    out,*_=scripted_run(tmp_path,monkeypatch,feedback=True)
    path=out/'synchronization.ndjson';rows=[json.loads(r) for r in path.read_text().splitlines()]
    if damage=='drop_d2a':rows=[r for r in rows if r['operation']!='d2a-apply']
    elif damage=='drop_analog':rows=[r for r in rows if not r['operation'].startswith('analog-')]
    elif damage=='iteration':rows[0]['iteration']=1000000
    else:rows[0],rows[1]=rows[1],rows[0]
    path.write_text(''.join(json.dumps(r,sort_keys=True,separators=(',',':'))+'\n' for r in rows));rewrite_hash(out,path.name)
    with pytest.raises((ValueError,RuntimeError)):validate_saved_source_cross(out)


def test_captured_sources_accept_normalized_logical_path_without_live_files(tmp_path):
    from tests.cross_helpers import cross_project
    from amsforge.project import load_project
    from amsforge.verification.source_cross import capture_source_cross_inputs
    project,cfg,deck=cross_project(tmp_path)
    value=json.loads(project.read_text());value['sources']=['./source.vams'];project.write_text(json.dumps(value))
    input=load_project(project)
    saved=capture_source_cross_inputs(input,cfg.read_bytes(),deck.read_bytes())
    assert saved['inputs/sources/source.vams']==input.sources[0].content


@pytest.mark.parametrize('logical',['./source.vams','alias.vams'])
def test_offline_capture_preserves_logical_and_resolved_source_identities(tmp_path,monkeypatch,logical):
    from amsforge.verification.source_cross import validate_saved_source_cross
    if logical=='alias.vams':(tmp_path/'alias.vams').symlink_to('source.vams')
    out,input,*_=scripted_run(tmp_path,monkeypatch,logical_source=logical)
    for source in input.sources:source.path.unlink()
    input.manifest_path.unlink()
    assert validate_saved_source_cross(out)['status']=='verified'


def test_captured_source_basename_does_not_overwrite_project_evidence(tmp_path):
    from tests.cross_helpers import SOURCE
    from amsforge.project import load_project
    from amsforge.verification.source_cross import capture_source_cross_inputs
    (tmp_path/'project.json').write_text(SOURCE)
    path=tmp_path/'manifest.json';path.write_text(json.dumps(dict(schema_version='1.0',top='top',sources=['project.json'])))
    input=load_project(path);saved=capture_source_cross_inputs(input,b'{}',b'deck')
    assert saved['inputs/project.json']==path.read_bytes()
    assert saved['inputs/sources/project.json']==input.sources[0].content


def test_saved_source_cross_verifies_without_original_inputs_or_native_startup(tmp_path,monkeypatch):
    from amsforge.verification.source_cross import validate_saved_source_cross
    out,input,config,module=scripted_run(tmp_path,monkeypatch)
    for source in input.sources:source.path.unlink()
    input.manifest_path.unlink()
    def forbidden(*a,**k):raise AssertionError('offline verification must not load native tools')
    monkeypatch.setattr('amsforge.backends.ngspice.shared.NgspiceSharedLibrary.load',forbidden)
    assert validate_saved_source_cross(out)['status']=='verified'


@pytest.mark.parametrize('artifact',['model.ir.json','inputs/sources/source.vams','source-cross-baseline.json','source-cross-notifications.ndjson','assignments.ndjson','voltages.ndjson','synchronization.ndjson'])
def test_saved_evidence_rejects_modified_bytes(tmp_path,monkeypatch,artifact):
    from amsforge.verification.source_cross import validate_saved_source_cross
    out,*_=scripted_run(tmp_path,monkeypatch)
    path=out/artifact;path.write_bytes(path.read_bytes()+b'corruption')
    with pytest.raises((ValueError,RuntimeError)):validate_saved_source_cross(out)


def rewrite_hash(out,name):
    m=json.loads((out/'manifest.json').read_text());digest=hashlib.sha256((out/name).read_bytes()).hexdigest()
    m['source_cross_artifacts'][name]=digest
    if name.startswith('inputs/'):m['source_cross_input_evidence']['artifacts'][name]=digest
    for role in ('baseline','notifications'):
        if m['source_cross_events'][role]['file']==name:m['source_cross_events'][role]['sha256']=digest
    (out/'manifest.json').write_text(json.dumps(m))


@pytest.mark.parametrize('damage',['baseline','notification_direction','notification_time','notification_id','inventory','capability','state_boolean','assignment'])
def test_semantic_damage_is_rejected_even_when_artifact_hashes_are_updated(tmp_path,monkeypatch,damage):
    from amsforge.verification.source_cross import validate_saved_source_cross
    out,*_=scripted_run(tmp_path,monkeypatch)
    m=json.loads((out/'manifest.json').read_text())
    if damage in ('inventory','capability'):
        if damage=='inventory':m['source_cross_events']['inventory'][0]['direction']=-1
        else:m['source_cross_events']['capability']['physical_probes']['smooth']='f'*64
        (out/'manifest.json').write_text(json.dumps(m))
    else:
        name={'baseline':'source-cross-baseline.json','state_boolean':'state.json','assignment':'assignments.ndjson'}.get(damage,'source-cross-notifications.ndjson')
        path=out/name
        if damage=='baseline':
            b=json.loads(path.read_text());b['states'][0]['value']=1;path.write_text(json.dumps(b))
        elif damage=='state_boolean':
            b=json.loads(path.read_text());b['declarations'][0]['value']=True;path.write_text(json.dumps(b))
        else:
            rows=[json.loads(line) for line in path.read_text().splitlines()]
            if damage=='notification_direction':rows[0]['direction']=-1
            elif damage=='notification_time':rows[0]['time']['numerator']+=1
            elif damage=='notification_id':rows[0]['observation_id']+=1
            else:rows[0]['value']=2
            path.write_text(''.join(json.dumps(r)+'\n' for r in rows))
        rewrite_hash(out,name)
    with pytest.raises((ValueError,RuntimeError)):validate_saved_source_cross(out)


def test_boolean_inventory_direction_is_not_an_integer(tmp_path,monkeypatch):
    from amsforge.verification.source_cross import validate_saved_source_cross
    out,*_=scripted_run(tmp_path,monkeypatch)
    p=out/'manifest.json';m=json.loads(p.read_text());m['source_cross_events']['inventory'][0]['direction']=True;p.write_text(json.dumps(m))
    with pytest.raises((ValueError,RuntimeError)):validate_saved_source_cross(out)


def test_parent_rejects_cross_result_with_modified_monitor_inventory(tmp_path,monkeypatch):
    import time
    from amsforge.project_job_protocol import capture_job
    from amsforge.project_job_supervisor import WorkerOutcome
    from amsforge.project_job_publish import validate_worker_result
    out,input,config,module=scripted_run(tmp_path,monkeypatch)
    manifest=json.loads((out/'manifest.json').read_text());digest=manifest['ngspice_shared_library_sha256']
    manifest['ngspice_thread_policy']=dict(schema_version='1.0',command='set num_threads=1',requested=1,observed=1,setup_phase='before_osdi_and_circuit_load',library_sha256=digest,omp_num_threads_environment=None)
    manifest['openmp_num_threads']='not configured: runtime default'
    (out/'manifest.json').write_text(json.dumps(manifest))
    job=capture_job(input,(tmp_path/'bridges.json').read_bytes(),(tmp_path/'testbench.cir').read_bytes(),None,None,4000,tmp_path/'published','nonce')
    terminal=dict(schema_version='1.0',status='success',nonce='nonce',input_sha256=dict(project=input.manifest_sha256,config=hashlib.sha256(job.config_bytes).hexdigest(),deck=hashlib.sha256(job.deck_bytes).hexdigest(),policy=None,solver=None,sources={str(s.path):s.sha256 for s in input.sources}),result_sha256={p.relative_to(out).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in out.rglob('*') if p.is_file()})
    record=tmp_path/'record.json';record.write_text(json.dumps(terminal))
    outcome=WorkerOutcome(0,False,True,False,False,time.monotonic()+30,.1,1,1,0,2,0.,0.,0.)
    assert validate_worker_result(job,outcome,out,record)['ir_schema_version']=='1.12'
    manifest['source_cross_events']['inventory'][0]['source_origin']='unknown'
    (out/'manifest.json').write_text(json.dumps(manifest));terminal['result_sha256']['manifest.json']=hashlib.sha256((out/'manifest.json').read_bytes()).hexdigest();record.write_text(json.dumps(terminal))
    with pytest.raises((ValueError,RuntimeError)):validate_worker_result(job,outcome,out,record)


def test_explicit_saved_source_cross_cli_mode(tmp_path,monkeypatch):
    from amsforge.cli import main
    out,*_=scripted_run(tmp_path,monkeypatch)
    report=tmp_path/'verification'
    assert main(['verify',str(out),'--source-cross','--output-dir',str(report)])==0
    value=json.loads((report/'verification.json').read_text())
    assert value['status']=='verified' and value['notifications']==3
