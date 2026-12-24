# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Independent review regressions at the production evidence boundaries."""
from copy import deepcopy
from dataclasses import asdict
import os
from pathlib import Path
import subprocess
import sys
import pytest
from scripts.performance.native_comparison import capture, controls, contracts as c, storage as s, commands, freeze, trial, audit
from tests.performance.native_comparison.test_controls import repo
from tests.performance.native_comparison.test_trial import setup_trial, measurement


def test_cli_conditional_validation_receives_selected_engine(tmp_path,monkeypatch):
    case=capture.prepare_case(c.case_definitions()[8],tmp_path/'case')
    from amsforge.project_job_protocol import read_job_bundle
    job=read_job_bundle(Path(case['raw_bundle']))
    # Exercise the real CLI validation dispatch while replacing costly scientific consumers.
    manifest=dict(status='completed',until_tick=job.until_tick,project_path=str(job.project.manifest_path),project_sha256=job.project.manifest_sha256,
        sources=[{'path':str(x.path),'sha256':x.sha256} for x in job.project.sources],bridges_sha256=commands.__dict__.get('unused','x'))
    result=tmp_path/'trial/result'; result.mkdir(parents=True)
    s.write_new(result/'manifest.json',{})
    monkeypatch.setattr(commands,'_inputs',lambda *args:None)
    monkeypatch.setattr(commands,'validate_engine',lambda *args:None)
    monkeypatch.setattr(commands,'validate_tools',lambda *args:None,raising=False)
    import amsforge.project_job_publish as publish
    monkeypatch.setattr(publish,'_validate_native_identity',lambda *args:None)
    import amsforge.probes.recording.project as recording
    monkeypatch.setattr(recording,'validate_recording_result',lambda *args:None)
    def actual_engine_contract(expected,manifest,result,actual):
        if expected.event_engine!='rust': raise ValueError('source-cross worker event engine differs from request')
    monkeypatch.setattr(publish,'_validate_conditional_evidence',actual_engine_contract)
    # The preceding checks are covered separately; this pins the real branch's expected job.
    value={'capture':{'cases':[case]*16},'execution':{'native_worker':'/native','tools':{},'build':{'native_engine':{},'native_build':{}}}}
    s.write_new(result/'native-build-identity.json',{})
    (result/'manifest.json').write_bytes(s.canonical({'cosim_backend':{'kind':'rust-native','schema_version':'1.0'},
        'execution_supervision':{'mode':'process-group-worker','descendants_reaped':True,'deadline_seconds':120}}))
    key=next(k for k in c.schedule() if k['case_index']==8 and k['arm']=='N' and k['boundary']=='cli')
    commands.validate_output(key,value,tmp_path/'trial',measurement(),deadline=1.)


def test_plain_bundle_cannot_be_relabelled_recorded(tmp_path):
    definitions=c.case_definitions(); case=capture.prepare_case(definitions[8],tmp_path/'case')
    case.update(definitions[9])
    with pytest.raises(ValueError,match='record'): capture.validate_case(case)


@pytest.mark.parametrize('damage',['revision','package'])
def test_shipping_snapshot_is_joined_to_original_git_tree(repo,tmp_path,damage):
    root,sha=repo; control=controls.capture(root,sha,sha,tmp_path/'controls')['shipping-before']
    if damage=='revision': control['revision']='not-a-commit'
    else:
        (Path(control['package'])/'__init__.py').write_text('version=99\n'); control['inventory']=s.inventory(Path(control['package']))
    with pytest.raises(ValueError): controls.verify(control)


def test_failed_development_report_cannot_satisfy_official_prerequisites(tmp_path):
    root=tmp_path/'evidence'; root.mkdir(); s.write_new(root/'report.json',{'mode':'development','status':'failed','launcher':'docker'})
    execution={'build':{'native_build':{'profile':'release'}},'images':{'docker':'sha256:'+'a'*64,'podman':'sha256:'+'b'*64}}
    stages=[dict(stage=name,status='passed',build=execution['build'],images=execution['images'],evidence=[dict(root=str(root),inventory=s.inventory(root))]) for name in freeze.STAGES]
    with pytest.raises(ValueError): freeze.validate_prerequisites({'stages':stages},execution,official=True)


def test_observed_native_libraries_must_match_frozen_tools(tmp_path):
    tools={name:{'path':'/tools/'+name,'sha256':letter*64} for name,letter in [('ngspice','a'),('zlib','b'),('extension','c')]}
    manifest={'ngspice_shared_library':'/tools/ngspice','ngspice_shared_library_sha256':'a'*64}
    s.write_new(tmp_path/'native-build-identity.json',{'linked_zlib':{'library_path':'/tools/zlib','library_sha256':'b'*64}})
    commands.validate_tools(manifest,'N',{'tools':tools},tmp_path)
    manifest['ngspice_shared_library_sha256']='d'*64
    with pytest.raises(ValueError): commands.validate_tools(manifest,'N',{'tools':tools},tmp_path)
    manifest['ngspice_shared_library_sha256']='a'*64
    (tmp_path/'native-build-identity.json').write_bytes(s.canonical({'linked_zlib':{'library_path':'/tools/zlib','library_sha256':'e'*64}}))
    with pytest.raises(ValueError): commands.validate_tools(manifest,'N',{'tools':tools},tmp_path)


def test_real_cleanup_error_exposes_observed_measurement(tmp_path,monkeypatch):
    from scripts.performance import runner
    def broken(self): raise RuntimeError('log cleanup failed')
    monkeypatch.setattr(runner.BoundedLog,'finish',broken)
    with pytest.raises(runner.CleanupError) as raised:
        runner.execute([sys.executable,'-c','import time; time.sleep(.08)'],tmp_path,timeout=2,interval=.005)
    raw=raised.value.measurement
    assert raw['resource_samples']>0 and raw['metrics']['sampled_tree_rss_bytes'].value>0
    assert raw['cleanup_verified'] is False


def test_malformed_cpu_is_failure_without_new_cpu_threshold():
    raw=measurement(); raw['metrics']['sampled_tree_cpu_seconds']={'value':'invalid-cpu','unit':'seconds','availability':'available','scope':'tree','method':'procfs','reason':None}
    row={'process':{},'resources':{},'wall_seconds':None,'peak_rss_bytes':None,'metric_diagnostics':[]}
    assert trial.metrics(row,raw,{'production_seconds':90,'rss_cap_bytes':None},'worker')=='metric_failure'


def passing_receipts(tmp_path):
    captured={'cases':c.case_definitions()}
    execution={'build':{'native_build':{'profile':'release'}},'images':{'docker':'sha256:'+'a'*64,'podman':'sha256:'+'b'*64}}
    checks={'implementation':['interfaces-complete'],'review':['whole-branch-review'],'tests':['focused','regression'],
        'release-build':['release-identity','dependency-closure'],'installed-mixed':['worker','cli','recording','cleanup'],
        'installed-source-cross':['worker','cli','saved-replay','recording','child-execution'],
        'installed-cdr':['worker','cli','nominal-repeat','refinement','reference-families'],
        'installed-cp-pll':['worker','cli','nominal-repeat','refinement','reference-correlation']}
    stages=[]
    for stage,names in checks.items():
        family={'installed-mixed':'rc','installed-source-cross':'source-cross','installed-cdr':'cdr','installed-cp-pll':'cp-pll'}.get(stage)
        evidence=[]
        for launcher in ('docker','podman') if family else (None,):
            root=tmp_path/(stage+'-'+str(launcher)); root.mkdir()
            receipt=c.record('qualification',stage=stage,status='passed',mode='qualification',launcher=launcher,
                build=execution['build'],image=execution['images'][launcher] if launcher else None,
                capture_sha256=s.digest(captured['cases']),case_ids=[d['id'] for d in captured['cases'] if family is None or d['family']==family],
                checks={n:'passed' for n in names})
            s.write_new(root/'qualification.json',receipt)
            evidence.append(dict(root=str(root),inventory=s.inventory(root)))
        stages.append(dict(stage=stage,status='passed',build=execution['build'],images=execution['images'],evidence=evidence))
    return {'stages':stages},execution,captured


def test_real_receipt_join_accepts_complete_and_rejects_one_launcher(tmp_path):
    gates,execution,captured=passing_receipts(tmp_path)
    freeze.validate_prerequisites(gates,execution,official=True,capture=captured)
    gates['stages'][-1]['evidence'].pop()
    with pytest.raises(ValueError,match='launcher coverage'): freeze.validate_prerequisites(gates,execution,official=True,capture=captured)


@pytest.mark.parametrize('field,value',[('status','failed'),('mode','development'),('image','sha256:'+'f'*64),('capture_sha256','f'*64)])
def test_rehashed_failed_or_different_receipt_is_rejected(tmp_path,field,value):
    gates,execution,captured=passing_receipts(tmp_path)
    item=gates['stages'][-1]['evidence'][0]; root=Path(item['root'])
    receipt=s.read_json(root/'qualification.json'); receipt[field]=value
    (root/'qualification.json').write_bytes(s.canonical(receipt)); item['inventory']=s.inventory(root)
    with pytest.raises(ValueError): freeze.validate_prerequisites(gates,execution,official=True,capture=captured)


def test_actual_extension_file_and_identity_are_joined(tmp_path,monkeypatch):
    from types import SimpleNamespace
    import amsforge.runtime.rust_core.loader as loader
    from amsforge.runtime.rust_core.provenance import runtime_identity
    binary=tmp_path/'runtime.so'; binary.write_bytes(b'captured extension')
    monkeypatch.setattr(loader,'load_runtime',lambda:SimpleNamespace(__file__=str(binary),__version__=__import__('amsforge').__version__,PROTOCOL_VERSION=4))
    value={'build':{'hybrid_engine':runtime_identity()},'tools':{'extension':{'path':str(binary),'sha256':s.file_digest(binary)}}}
    freeze.verify_hybrid(value)
    value['tools']['extension']['sha256']='a'*64
    with pytest.raises(ValueError,match='hybrid'): freeze.verify_hybrid(value)


def test_audit_rejects_substituted_cpu_before_reporting(tmp_path):
    raw=measurement(); s.write_new(tmp_path/'measurement.json',raw)
    row={'resources':deepcopy(raw['metrics']),'process':{k:v for k,v in raw.items() if k!='metrics'},'wall_seconds':1.,'peak_rss_bytes':1024}
    row['resources']['tree_user_cpu_seconds']['value']=99.
    with pytest.raises(ValueError,match='resource/process'):
        audit._validate_success(row,{'case_index':0,'boundary':'worker'},{'capture':{'cases':[{}]}},tmp_path,tmp_path/'out')


def test_trial_consumes_observed_cleanup_rss(tmp_path,setup_trial,monkeypatch):
    t,key,frozen=setup_trial
    from scripts.performance import runner
    def fail(*args,**kw):
        exc=runner.CleanupError('cleanup failed'); exc.measurement=measurement(cleanup_verified=False,descendant_failure=True); raise exc
    monkeypatch.setattr(runner,'execute',fail)
    row=t.run_trial(key,frozen,tmp_path/'trial')
    assert row['status']=='supervision_failure' and row['peak_rss_bytes']==1024
    assert s.read_json(tmp_path/'trial/measurement.json')['cleanup_verified'] is False
