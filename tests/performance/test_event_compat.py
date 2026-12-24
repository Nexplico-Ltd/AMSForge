# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Frozen M7.4 workloads, independent semantic checks, and complete evidence gates."""
from dataclasses import replace
from pathlib import Path
import hashlib
import json
import pytest
from amsforge.cli import main
from amsforge.performance.codec import parse_config,dumps
from tests.performance.test_compare import mutate
from tests.performance.test_compare_rust import rust_bundle,refresh
CONFIG=Path('scripts/performance/event-compat.json')


def compat_bundle(path,*,candidate=False,protocol=3):
    return rust_bundle(path,candidate=candidate,config_path=CONFIG,protocol=protocol)


@pytest.mark.parametrize('index,final',[ (0,2001),(1,1),(2,1334),(3,232)])
def test_compat_workloads_are_frozen_and_semantically_checked(tmp_path,index,final):
    from scripts.performance.workloads import materialize,check_semantics,prepare_probes,simulation_argv
    from scripts.performance.compat_workloads import materialize_compat
    scenario=parse_config(CONFIG.read_bytes()).scenarios[index]
    first,second=tmp_path/'first',tmp_path/'second'
    assert materialize(scenario,first)==materialize_compat(scenario,second)
    with pytest.raises(ValueError):materialize(replace(scenario,horizon=10000),tmp_path/'wrong')
    output=tmp_path/'run'
    prepare_probes(scenario,first)
    assert main(simulation_argv(scenario,first,output))==0
    assert check_semantics(scenario,output)['status']=='passed'
    state=json.loads((output/'state.json').read_text())
    mapping={r['symbol']:r['qualified'].split('.')[-1] for r in json.loads((output/'origin-map.json').read_text())['symbols']}
    values={mapping[d['name']]:d['value'] for d in state['declarations']}
    assert values['x0']==final and all(values[f'x{i}']==0 for i in range(1,32))
    for filename,change in [('assignments.ndjson','value'),('assignments.ndjson','delta'),('events.ndjson','extra'),('state.json','initialized')]:
        path=output/filename;original=path.read_bytes()
        if filename=='state.json':
            data=json.loads(original);data['declarations'][0]['initialized']=False;path.write_bytes(dumps(data))
        else:
            rows=[json.loads(line) for line in original.splitlines()]
            if change=='extra':rows.append(rows[-1])
            else:rows[len(rows)//2][change]+=1
            path.write_text(''.join(json.dumps(r)+'\n' for r in rows))
        with pytest.raises(ValueError):check_semantics(scenario,output)
        path.write_bytes(original)


def test_compat_policy_checks_complete_matrices(tmp_path):
    from scripts.performance.compare_event_compat import compare_runs,main as compare_main
    from scripts.performance.compare_rust import compare_runs as baseline_compare
    a,b=compat_bundle(tmp_path/'a'),compat_bundle(tmp_path/'b',candidate=True)
    report=compare_runs(a,b)
    assert report['status']=='success' and len(report['scenarios'])==4
    assert len(json.loads((a/'summary.json').read_bytes())['trials'])==32
    with pytest.raises(ValueError):baseline_compare(a,b)
    mutate(b,lambda row:row['metrics']['wall_seconds'].update(value=105.0001),all_ordinary=True,scenario='event-compat-computed')
    assert compare_runs(a,b)['status']=='failed'
    output=tmp_path/'comparison.json'
    assert compare_main(['--control',str(a),'--candidate',str(b),'--output',str(output)])==1
    before=output.read_bytes()
    assert compare_main(['--control',str(a),'--candidate',str(b),'--output',str(output)])==2
    assert output.read_bytes()==before


def test_compat_rss_boundary(tmp_path):
    from scripts.performance.compare_event_compat import compare_runs
    a,b=compat_bundle(tmp_path/'a'),compat_bundle(tmp_path/'b',candidate=True)
    name='event-compat-captured'
    mutate(b,lambda r:r['metrics']['sampled_tree_rss_bytes'].update(value=44*1024*1024),all_ordinary=True,scenario=name)
    assert compare_runs(a,b)['status']=='success'
    mutate(b,lambda r:r['metrics']['sampled_tree_rss_bytes'].update(value=44*1024*1024+1),all_ordinary=True,scenario=name)
    assert compare_runs(a,b)['status']=='failed'


@pytest.mark.parametrize('damage',['missing','duplicate','failed','input','configuration','engine','timing','image'])
def test_invalid_compat_evidence_is_rejected(tmp_path,damage):
    from scripts.performance.compare_event_compat import compare_runs
    a,b=compat_bundle(tmp_path/'a'),compat_bundle(tmp_path/'b',candidate=True)
    row=b/'trials/event-compat-computed-ordinary-0/trial.json'
    if damage=='missing':row.unlink();refresh(b)
    elif damage=='duplicate':
        p=b/'summary.json';data=json.loads(p.read_bytes());data['trials'].append(data['trials'][0]);p.write_bytes(dumps(data))
    elif damage=='failed':mutate(b,lambda r:r.update(status='execution_failure',exit_code=1),scenario='event-compat-computed')
    elif damage=='input':(b/'inputs/event-compat-computed/source.vams').write_text('modified')
    elif damage=='configuration':
        p=b/'resolved-config.json';data=json.loads(p.read_bytes());data['scenarios'][0]['horizon']=10000;p.write_bytes(dumps(data))
    elif damage=='engine':(row.parent/'simulation/manifest.json').write_bytes(b'{}')
    elif damage=='timing':mutate(b,lambda r:r['provenance'].update(timing_boundary='different'),scenario='event-compat-computed')
    else:
        p=b/'environment.json';env=json.loads(p.read_bytes());env['image_identity']='other-image';p.write_bytes(dumps(env))
        for p in (b/'trials').glob('*/trial.json'):
            data=json.loads(p.read_bytes());data['provenance']['image_identity']='other-image';p.write_bytes(dumps(data))
        refresh(b)
    with pytest.raises(ValueError):compare_runs(a,b)


def test_consistent_old_protocol_cannot_qualify_new_features(tmp_path):
    from scripts.performance.compare_event_compat import compare_runs
    a,b=compat_bundle(tmp_path/'a',protocol=2),compat_bundle(tmp_path/'b',candidate=True,protocol=2)
    with pytest.raises(ValueError,match='protocol'):compare_runs(a,b)


def test_consistent_wrong_compiler_cannot_qualify(tmp_path,monkeypatch):
    from scripts.performance.compare_event_compat import compare_runs
    from tests.performance.test_compare_rust import RUNTIME
    monkeypatch.setitem(RUNTIME['build'],'rustc','rustc 1.99.0')
    a,b=compat_bundle(tmp_path/'a'),compat_bundle(tmp_path/'b',candidate=True)
    with pytest.raises(ValueError,match='pinned'):compare_runs(a,b)


def test_compat_qualification_records_config_and_cleanup(tmp_path,monkeypatch):
    from scripts.performance import qualify_rust as q
    def launch(argv,log):log.write_text('retained execution');return 0
    monkeypatch.setattr(q,'_capture',_qualified_capture);monkeypatch.setattr(q,'_launch',launch)
    root=tmp_path/'evidence'
    report=q.run_qualification('docker','image',root,config=CONFIG)
    assert report['status']=='executed'
    assert report['config_sha256']==hashlib.sha256(CONFIG.read_bytes()).hexdigest()
    assert (root/'configuration.json').read_bytes()==CONFIG.read_bytes()
    assert [r['argv'][r['argv'].index('--config')+1] for r in report['executions']]==[str(CONFIG)]*2
    assert all(r['cleanup']['status']=='complete' for r in report['executions'])


def _qualified_capture(argv):
    if argv[0]=='git':return '' if 'status' in argv else 'f'*40
    if argv[1]=='ps':return ''
    if '{{.Id}}' in argv:return 'sha256:'+'a'*64
    if '{{json .Config.Env}}' in argv:return json.dumps(['AMSFORGE_REVISION='+'f'*40,'AMSFORGE_SOURCE_DIRTY_STATE=clean'])
    raise AssertionError(argv)


def test_qualification_rejects_configuration_outside_repository(tmp_path,monkeypatch):
    from scripts.performance import qualify_rust as q
    repo=tmp_path/'repo';repo.mkdir()
    external=tmp_path/'outside.json';external.write_bytes(CONFIG.read_bytes())
    monkeypatch.setattr(q,'ROOT',repo);monkeypatch.setattr(q,'_capture',_qualified_capture)
    with pytest.raises(ValueError,match='Repository configuration'):
        q.prepare('docker','image',tmp_path/'evidence',config=Path('../outside.json'))
    assert not (tmp_path/'evidence').exists()


def test_changed_configuration_stops_before_another_arm(tmp_path,monkeypatch):
    from scripts.performance import qualify_rust as q
    repo=tmp_path/'repo';repo.mkdir()
    config=repo/'config.json';config.write_bytes(CONFIG.read_bytes())
    monkeypatch.setattr(q,'ROOT',repo);monkeypatch.setattr(q,'_capture',_qualified_capture)
    def launch(argv,log):
        log.write_text('completed first arm')
        config.write_bytes(config.read_bytes()+b'\n')
        return 0
    monkeypatch.setattr(q,'_launch',launch)
    root=tmp_path/'evidence'
    with pytest.raises(ValueError,match='configuration changed'):
        q.run_qualification('docker','image',root,config=config)
    assert (root/'control/execution.json').is_file()
    assert not (root/'candidate').exists()


def test_unknown_compatibility_id_cannot_silently_use_baseline(tmp_path):
    from scripts.performance.workloads import materialize
    from amsforge.performance.model import Scenario
    with pytest.raises(ValueError,match='registered'):
        materialize(Scenario('event-compat-unknown','event',20000,10,1),tmp_path/'inputs')


def test_compat_rust_artifacts_match_reference(tmp_path):
    import importlib.util
    import os
    if importlib.util.find_spec('amsforge_rust_runtime') is None:
        if os.environ.get('AMSFORGE_REQUIRE_RUST_RUNTIME')=='1':pytest.fail('Required Rust runtime missing.')
        pytest.skip('Optional Rust runtime missing.')
    from scripts.performance.workloads import materialize,prepare_probes,simulation_argv,check_semantics
    for scenario in parse_config(CONFIG.read_bytes()).scenarios:
        root=tmp_path/scenario.id;root.mkdir()
        inputs=root/'inputs';materialize(scenario,inputs);prepare_probes(scenario,inputs)
        for engine in ('python','rust'):
            output=root/engine
            assert main([*simulation_argv(scenario,inputs,output),'--event-engine',engine])==0
            assert check_semantics(scenario,output)['status']=='passed'
        for name in ('model.ir.json','events.ndjson','assignments.ndjson','state.json','probe-observations.ndjson.gz'):
            assert (root/'python'/name).read_bytes()==(root/'rust'/name).read_bytes(),(scenario.id,name)
