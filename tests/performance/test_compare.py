# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Fixed acceptance arithmetic and rejection of incomplete measurement evidence."""
from dataclasses import asdict
import hashlib
import json
from pathlib import Path

import pytest

from amsforge.performance.codec import dumps, encode_trial, parse_config
from amsforge.performance.model import Metric, TrialRecord
from amsforge.performance.report import summarize

MIB = 1024 * 1024


def bundle(root, *, candidate=False, launcher='docker', rss=40*MIB, config_path=None):
    root.mkdir()
    config_bytes = Path(config_path or 'scripts/performance/baseline.json').read_bytes()
    config = parse_config(config_bytes)
    env = dict(python='3.12.3', dependencies={'amsforge':'0.4.0','lark':'1.3.1'},
               os='Linux', machine='x86_64', cpu_model='test cpu', cpu_affinity=[0,1],
               resource_limits={'cpu.max':'max','memory.max':'max'},
               threads={'OMP_NUM_THREADS':'1','OPENBLAS_NUM_THREADS':'1'},
               clock_ticks_per_second=100, memory_page_bytes=4096,
               executable='/opt/amsforge/venv/bin/python', package_path='/opt/amsforge/venv/lib/amsforge/__init__.py',
               revision=('b' if candidate else 'a')*40, image_identity='image-'+str(candidate),
               environment_id='env-'+str(candidate), dirty=False, tracked_changes_sha256=None,
               launcher=launcher, inputs={}, benchmark_sources={'scripts/performance/runner.py':'c'*64})
    (root/'resolved-config.json').write_bytes(dumps({'schema_version':'1.0', **asdict(config)}))
    (root/'environment.json').write_bytes(dumps(env))
    trials = []
    for scenario in config.scenarios:
        inputs = root/'inputs'/scenario.id
        inputs.mkdir(parents=True)
        (inputs/'source.vams').write_text('module top; endmodule\n')
        hashes = {'source.vams':hashlib.sha256((inputs/'source.vams').read_bytes()).hexdigest()}
        schedule = [('ordinary',0,True)] + [('ordinary',n,False) for n in range(config.repetitions)] + [('instrumented',0,False),('profiled',0,False)]
        for mode, repetition, warmup in schedule:
            identifier = f'{scenario.id}-{mode}-{repetition}'+('-warmup' if warmup else '')
            wall = (90 if scenario.id=='event-probes-16' else 95 if scenario.id=='mixed-probes-16' else 105) if candidate else 100
            if warmup or mode!='ordinary': wall = 10000 if candidate else 1
            metrics = {'wall_seconds':Metric(wall,'seconds','monotonic launch-to-exit','CLI process tree','available'),
                       'sampled_tree_rss_bytes':Metric(rss,'bytes','linux-procfs-sampling','CLI process tree','partial','sampled')}
            provenance = env | dict(inputs=hashes, required_repetitions=config.repetitions, sample_interval_seconds=.01,
                simulation_horizon_ticks=scenario.horizon, source_delay_ticks=scenario.delay,
                selected_scalar_probes=scenario.probes, additional_voltage_probes=int(scenario.family=='mixed' and scenario.probes>0),
                timing_boundary='CLI launch to exit; excludes inputs, plan preparation and postchecks', native_run={'ngspice_shared_library_sha256':'d'*64})
            row = TrialRecord(identifier,scenario.id,mode,repetition,warmup,'success',0,metrics,provenance,{})
            directory = root/'trials'/identifier
            directory.mkdir(parents=True)
            (directory/'trial.json').write_bytes(encode_trial(row))
            trials.append(row)
    (root/'summary.json').write_bytes(dumps(summarize(tuple(trials))))
    return root


def mutate(root, change, *, all_ordinary=False, scenario="event-center"):
    from amsforge.performance.codec import decode_trial
    path = root/f'trials/{scenario}-ordinary-0/trial.json'
    paths = sorted((root/'trials').glob(f'{scenario}-ordinary-*/trial.json')) if all_ordinary else [path]
    for path in paths:
        if all_ordinary and 'warmup' in str(path):
            continue
        data = json.loads(path.read_bytes())
        change(data)
        path.write_bytes(dumps(data))
    try:
        rows = tuple(decode_trial(p.read_bytes()) for p in sorted((root/'trials').glob('*/trial.json')))
        (root/'summary.json').write_bytes(dumps(summarize(rows)))
    except ValueError:
        pass


def test_primary_targets_and_regression_boundaries(tmp_path):
    from scripts.performance.compare import compare_runs
    control=bundle(tmp_path/'control'); candidate=bundle(tmp_path/'candidate',candidate=True)
    report=compare_runs(control,candidate)
    assert report['status']=='success'
    assert len(report['scenarios'])==14
    assert report['scenarios']['event-probes-16']['wall']['candidate']['median']==90
    mutate(candidate,lambda d:d['metrics']['wall_seconds'].update(value=105.0001),all_ordinary=True)
    assert compare_runs(control,candidate)['status']=='failed'


@pytest.mark.parametrize('base,allowance',[(40*MIB,4*MIB),(100*MIB,5*MIB)])
def test_rss_budget_uses_larger_allowance(tmp_path,base,allowance):
    from scripts.performance.compare import compare_runs
    control=bundle(tmp_path/'control',rss=base); candidate=bundle(tmp_path/'candidate',candidate=True,rss=base+allowance)
    assert compare_runs(control,candidate)['status']=='success'
    mutate(candidate,lambda d:d['metrics']['sampled_tree_rss_bytes'].update(value=base+allowance+1),all_ordinary=True)
    assert compare_runs(control,candidate)['status']=='failed'


@pytest.mark.parametrize('case',['missing','duplicate','diagnostic','summary','rss','bool','nan','unit','launcher','threads','native','inputs','dirty'])
def test_invalid_evidence_never_qualifies(tmp_path,case):
    from scripts.performance.compare import compare_runs
    control=bundle(tmp_path/'control'); candidate=bundle(tmp_path/'candidate',candidate=True)
    if case=='missing': (candidate/'trials/event-center-ordinary-0/trial.json').unlink()
    elif case=='duplicate':
        path=candidate/'trials/duplicate';path.mkdir();(path/'trial.json').write_bytes((candidate/'trials/event-center-ordinary-0/trial.json').read_bytes())
    elif case=='diagnostic':
        path=candidate/'trials/event-center-profiled-0/trial.json';d=json.loads(path.read_bytes());d['status']='timeout';path.write_bytes(dumps(d))
    elif case=='summary':
        path=candidate/'summary.json';d=json.loads(path.read_bytes());d['groups'][0]['metrics']['wall_seconds']['distribution']['median']=0;path.write_bytes(dumps(d))
    elif case=='inputs': (candidate/'inputs/event-center/source.vams').write_text('changed')
    else:
        def change(d):
            if case=='rss':d['metrics']['sampled_tree_rss_bytes'].update(value=None,availability='unavailable')
            if case=='bool':d['metrics']['wall_seconds']['value']=True
            if case=='nan':d['metrics']['wall_seconds']['value']=float('inf')
            if case=='unit':d['metrics']['wall_seconds']['unit']='milliseconds'
            if case=='launcher':d['provenance']['launcher']='podman'
            if case=='threads':d['provenance']['threads']={'OMP_NUM_THREADS':'2'}
            if case=='native':d['provenance']['native_run']['ngspice_shared_library_sha256']='e'*64
            if case=='dirty':d['provenance']['dirty']=True
        if case=='nan':
            path=candidate/'trials/event-center-ordinary-0/trial.json';d=json.loads(path.read_bytes());change(d);path.write_text(json.dumps(d))
        else:mutate(candidate,change)
    with pytest.raises(ValueError):compare_runs(control,candidate)


def test_comparison_output_preserves_existing_file(tmp_path):
    from scripts.performance.compare import main
    control=bundle(tmp_path/'control'); candidate=bundle(tmp_path/'candidate',candidate=True)
    output=tmp_path/'comparison.json';output.write_bytes(b'keep')
    args=['--control',str(control),'--candidate',str(candidate),'--output',str(output)]
    assert main(args)==2
    assert output.read_bytes()==b'keep'
    output.unlink()
    mutate(candidate,lambda d:d['metrics']['wall_seconds'].update(value=106),all_ordinary=True)
    assert main(args)==1
    assert json.loads(output.read_bytes())['status']=='failed'


@pytest.mark.parametrize('launcher',['docker','podman'])
def test_launchers_are_compared_separately(tmp_path,launcher):
    from scripts.performance.compare import compare_runs
    c=bundle(tmp_path/'control',launcher=launcher);n=bundle(tmp_path/'candidate',launcher=launcher,candidate=True)
    assert compare_runs(c,n)['launcher']==launcher


@pytest.mark.parametrize('scenario,value',[('event-probes-16',90.0001),('mixed-probes-16',95.0001)])
def test_primary_target_just_above_limit_fails(tmp_path,scenario,value):
    from scripts.performance.compare import compare_runs
    control=bundle(tmp_path/'control'); candidate=bundle(tmp_path/'candidate',candidate=True)
    mutate(candidate,lambda d:d['metrics']['wall_seconds'].update(value=value),all_ordinary=True,scenario=scenario)
    report=compare_runs(control,candidate)
    assert report['status']=='failed'
    assert report['scenarios'][scenario]['wall']['target_pass'] is False


def test_plan_comparison_allows_only_recorded_selection_path(tmp_path):
    from scripts.performance.compare import compare_runs
    from scripts.performance.workloads import materialize, prepare_probes
    from amsforge.performance.codec import decode_trial
    control=bundle(tmp_path/'control'); candidate=bundle(tmp_path/'candidate',candidate=True)
    scenario=next(s for s in parse_config(Path('scripts/performance/baseline.json').read_bytes()).scenarios if s.id=='event-center')
    for root in (control,candidate):
        folder=root/'inputs/event-center'
        (folder/'source.vams').unlink();folder.rmdir()
        materialize(scenario,folder);prepare_probes(scenario,folder)
        hashes={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.iterdir()}
        for p in (root/'trials').glob('event-center-*/trial.json'):
            data=json.loads(p.read_bytes());data['provenance']['inputs']=hashes;p.write_bytes(dumps(data))
            (p.parent/'descriptor.json').write_bytes(dumps({'inputs':str(folder)}))
        rows=tuple(decode_trial(p.read_bytes()) for p in sorted((root/'trials').glob('*/trial.json')))
        (root/'summary.json').write_bytes(dumps(summarize(rows)))
    report=compare_runs(control,candidate)
    assert report['status']=='success'
    assert report['path_differences']['event-center']
    plan=candidate/'inputs/event-center/plan.json'
    data=json.loads(plan.read_bytes())
    data['probe_plan']['probes'][0]['selection_sources'][0]['source_location']['path']='/unrelated/probes.json'
    plan.write_bytes(dumps(data))
    digest=hashlib.sha256(plan.read_bytes()).hexdigest()
    for p in (candidate/'trials').glob('event-center-*/trial.json'):
        data=json.loads(p.read_bytes());data['provenance']['inputs']['plan.json']=digest;p.write_bytes(dumps(data))
    rows=tuple(decode_trial(p.read_bytes()) for p in sorted((candidate/'trials').glob('*/trial.json')))
    (candidate/'summary.json').write_bytes(dumps(summarize(rows)))
    with pytest.raises(ValueError):compare_runs(control,candidate)


def _fifteen_repetition_config(tmp_path):
    data = json.loads(Path('scripts/performance/baseline.json').read_text())
    data['repetitions'] = 15
    path = tmp_path/'baseline-15.json'
    path.write_text(json.dumps(data))
    return path


def test_read_accepts_configured_fifteen_repetitions(tmp_path):
    from scripts.performance.compare import _read
    config = _fifteen_repetition_config(tmp_path)
    root = bundle(tmp_path/'matrix', config_path=config)
    data = _read(root, frozen_config=config)
    ordinary = [row for row in data['summary']['trials'] if row['mode'] == 'ordinary' and not row['warmup']]
    assert len(ordinary) == 15*len(parse_config(config.read_bytes()).scenarios)


def test_read_rejects_missing_ordinary_sample(tmp_path):
    from scripts.performance.compare import _read
    config = _fifteen_repetition_config(tmp_path)
    root = bundle(tmp_path/'matrix', config_path=config)
    summary = json.loads((root/'summary.json').read_text())
    summary['trials'] = [row for row in summary['trials'] if row['id'] != 'event-center-ordinary-14']
    (root/'summary.json').write_bytes(dumps(summary))
    with pytest.raises(ValueError):
        _read(root, frozen_config=config)
