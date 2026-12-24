# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
import json
from pathlib import Path
import pytest
from tests.performance.test_compare import bundle,mutate
from amsforge.performance.codec import dumps,decode_trial
from amsforge.performance.report import summarize

RUNTIME=dict(identity=dict(schema_version='1.0',engine='rust',distribution_version='0.4.0',protocol_version=2,extension_sha256='e'*64),
             build=dict(rustc='rustc 1.75.0',cargo='cargo 1.75.0',target='x86_64-unknown-linux-gnu',cargo_lock_sha256='a'*64,source_sha256='b'*64,build_requirements_sha256='c'*64))


def rust_bundle(path,*,candidate=False,config_path=None,protocol=2):
    root=bundle(path,config_path=config_path)
    import copy
    runtime=copy.deepcopy(RUNTIME)
    runtime['identity']['protocol_version']=protocol
    env=json.loads((root/'environment.json').read_bytes())
    env.update(event_runtime=runtime,event_engine_policy='rust' if candidate else 'python')
    (root/'environment.json').write_bytes(dumps(env))
    for p in (root/'trials').glob('*/trial.json'):
        row=json.loads(p.read_bytes());name=row['scenario_id']
        actual='rust' if candidate and name.startswith('event-') else 'python'
        row['provenance'].update(event_runtime=runtime,event_engine=dict(requested=env['event_engine_policy'],resolved=actual,actual=actual))
        if candidate and row['mode']=='ordinary' and not row['warmup']:
            row['metrics']['wall_seconds']['value']=80 if name in ('event-delay-1','event-horizon-200000') else 105
        p.write_bytes(dumps(row))
        (p.parent/'descriptor.json').write_bytes(dumps(dict(schema_version='1.1',event_engine=actual)))
        (p.parent/'simulation').mkdir()
        (p.parent/'simulation/manifest.json').write_bytes(dumps({'event_engine':runtime['identity']} if actual=='rust' else {}))
    refresh(root)
    return root


def refresh(root):
    rows=tuple(decode_trial(p.read_bytes()) for p in sorted((root/'trials').glob('*/trial.json')))
    (root/'summary.json').write_bytes(dumps(summarize(rows)))


def test_fixed_dense_targets_and_regression_limits(tmp_path):
    from scripts.performance.compare_rust import compare_runs
    a=rust_bundle(tmp_path/'a');b=rust_bundle(tmp_path/'b',candidate=True)
    report=compare_runs(a,b)
    assert report['status']=='success'
    assert len(report['scenarios'])==14
    for primary in ('event-delay-1','event-horizon-200000'):
        assert report['scenarios'][primary]['wall']['ratio']==.8
    mutate(b,lambda row:row['metrics']['wall_seconds'].update(value=80.0001),all_ordinary=True,scenario='event-delay-1')
    assert compare_runs(a,b)['status']=='failed'


@pytest.mark.parametrize('case',['engine','descriptor','revision','extension','summary','missing','timing','rss','failed'])
def test_invalid_engine_evidence_never_qualifies(tmp_path,case):
    from scripts.performance.compare_rust import compare_runs
    a=rust_bundle(tmp_path/'a');b=rust_bundle(tmp_path/'b',candidate=True)
    p=b/'trials/event-delay-1-ordinary-0/trial.json'
    if case=='engine':(p.parent/'simulation/manifest.json').write_bytes(b'{}')
    elif case=='descriptor':(p.parent/'descriptor.json').write_bytes(dumps(dict(schema_version='1.1',event_engine='python')))
    elif case=='missing':p.unlink()
    elif case=='summary':
        d=json.loads((b/'summary.json').read_bytes());d['status']='failed';(b/'summary.json').write_bytes(dumps(d))
    else:
        row=json.loads(p.read_bytes())
        if case=='revision':row['provenance']['revision']='9'*40
        if case=='extension':row['provenance']['event_runtime']['identity']['extension_sha256']='0'*64
        if case=='timing':row['provenance']['timing_boundary']='different'
        if case=='rss':row['metrics']['sampled_tree_rss_bytes'].update(value=None,availability='unavailable',reason='unavailable in fixture')
        if case=='failed':row['status']='execution_failure';row['exit_code']=1
        p.write_bytes(dumps(row));refresh(b)
    with pytest.raises(ValueError):compare_runs(a,b)


def test_existing_comparison_output_is_preserved(tmp_path):
    from scripts.performance.compare_rust import main
    output=tmp_path/'keep';output.write_text('original')
    assert main(['--control','absent','--candidate','absent','--output',str(output)])==2
    assert output.read_text()=='original'


@pytest.mark.parametrize('base,allowance',[(40*1024*1024,4*1024*1024),(100*1024*1024,5*1024*1024)])
def test_rust_rss_budget_exact_boundary(tmp_path,base,allowance):
    from scripts.performance.compare_rust import compare_runs
    a=rust_bundle(tmp_path/'a');b=rust_bundle(tmp_path/'b',candidate=True)
    for root,value in ((a,base),(b,base+allowance)):
        for p in (root/'trials').glob('*/trial.json'):
            row=json.loads(p.read_bytes());row['metrics']['sampled_tree_rss_bytes']['value']=value;p.write_bytes(dumps(row))
        refresh(root)
    assert compare_runs(a,b)['status']=='success'
    mutate(b,lambda row:row['metrics']['sampled_tree_rss_bytes'].update(value=base+allowance+1),all_ordinary=True)
    assert compare_runs(a,b)['status']=='failed'


@pytest.mark.parametrize('key,value',[('rustc','rustc 1.98.1'),('cargo','cargo 1.98.0'),('target','aarch64-unknown-linux-gnu')])
def test_consistently_wrong_build_pin_is_rejected(tmp_path,key,value):
    from scripts.performance.compare_rust import compare_runs
    a=rust_bundle(tmp_path/'a');b=rust_bundle(tmp_path/'b',candidate=True)
    for root in (a,b):
        p=root/'environment.json';data=json.loads(p.read_bytes())
        data['event_runtime']['build'][key]=value;p.write_bytes(dumps(data))
        for p in (root/'trials').glob('*/trial.json'):
            row=json.loads(p.read_bytes());row['provenance']['event_runtime']['build'][key]=value;p.write_bytes(dumps(row))
        refresh(root)
    with pytest.raises(ValueError,match='pinned'):compare_runs(a,b)
