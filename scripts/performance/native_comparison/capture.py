# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Capture complete fixed workloads using deterministic product preparation."""
import argparse
from pathlib import Path
import hashlib
import json
import shutil
import tempfile
from amsforge.performance.model import Scenario
from amsforge.project import load_project
from amsforge.project_job_protocol import capture_job, write_job_bundle, read_job_bundle
from amsforge.prepared_mixed.prepare import prepare_mixed, write_prepared_bundle, read_prepared_bundle
from scripts.performance.workloads import materialize, prepare_probes
from . import controls
from .contracts import case_definitions, record, validate
from .storage import inventory, verify_inventory, read_json, write_new, digest

ROOT=Path(__file__).resolve().parents[3]
SCIENTIFIC=['model.ir.json','state.json','events.ndjson','assignments.ndjson','synchronization.ndjson',
            'sampled-voltages.ndjson','voltages.ndjson','origin-map.json']


def stamp(value):
    return dict(numerator=value.numerator,denominator=value.denominator)


def _external(path):
    from tests.cp_pll_workspace import validate_source_directory
    expected=read_json(ROOT/'benchmarks/cp_pll/external_sources.json')['files']
    return validate_source_directory(Path(path),expected)


def _cross(definition, destination):
    from tests.cross_helpers import SOURCE, cross_project
    variant=definition['parameters']['variant']
    source=SOURCE
    if variant=='feedback':
        source=source.replace('module top(clk)','module top(control,clk)').replace('output clk;', 'input control; electrical control; output clk;')
        source=source.replace('idtmod(1e9,','idtmod(1e9+1e8*V(control),').replace('count=count+1','count=1')
    destination.mkdir()
    project,config,deck=cross_project(destination,source=source)
    cfg=read_json(config)
    if variant=='half-step': cfg['backends']['ngspice']['max_step_seconds']['denominator']*=2
    if variant=='feedback':
        cfg['bridges']['d2a']=[dict(id='drive',source='top.count',channel='drive',quantity='voltage',value_map=[[0,0.0],[1,.01]],update='ideal')]
        cfg['backends']['ngspice']['d2a']=[dict(channel='drive',source_name='Vcontrol',source_kind='voltage')]
        deck.write_text('Source feedback\npre_osdi model.osdi\n.model af_instance af_model\nVcontrol ctl 0 dc 0 external\nN1 ctl clk af_instance\n.tran 1p 4n\n.end\n')
    config.write_text(json.dumps(cfg))
    solver=destination/'solver.json'
    write_new(solver,dict(schema_version='1.0',backend='ngspice',options=dict(reltol=1e-9,abstol=1e-15,vntol=1e-12)))
    plan=policy=None
    if definition['parameters']['recording']:
        from amsforge.cli import main
        request,plan,policy=(destination/n for n in ('probes.json','plan.json','recording-policy.json'))
        write_new(request,dict(schema_version='1.0',probes=[dict(select='top.count',operation='event_value')]))
        write_new(policy,dict(schema_version='1.0',accepted_analog_samples=False))
        if main(['probe','validate','--project',str(project),'--bridges',str(config),'--testbench',str(deck),'--config',str(request),'--output',str(plan)])!=0:
            raise ValueError('source-cross probe preparation failed')
    return project,config,deck,solver,plan,policy


def prepare_case(definition: dict, destination: Path, *, cp_pll_sources: Path | None=None) -> dict:
    if definition not in case_definitions(): raise ValueError('unknown workload definition')
    destination=Path(destination).absolute()
    family=definition['family']; parameters=definition['parameters']
    policy=solver=plan=recording=None
    if family=='rc':
        scenario=Scenario(definition['id'],'mixed',parameters['horizon'],parameters['delay'],parameters['probes'])
        materialize(scenario,destination)
        probes=prepare_probes(scenario,destination)
        if probes: plan,recording=probes
        project,config,deck=(destination/n for n in ('project.json','bridges.json','deck.cir'))
        horizon=parameters['horizon']; fixture=ROOT/'benchmarks/performance'
    elif family=='source-cross':
        project,config,deck,solver,plan,recording=_cross(definition,destination)
        horizon=4000; fixture=ROOT/'tests/integration'
    else:
        fixture=ROOT/'benchmarks'/('cdr' if family=='cdr' else 'cp_pll')
        sources=_external(cp_pll_sources) if family=='cp-pll' else None
        shutil.copytree(fixture,destination,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
        if sources:
            for relative in read_json(fixture/'external_sources.json')['files']:
                target=destination/relative; target.parent.mkdir(parents=True,exist_ok=True); shutil.copyfile(sources/relative,target)
        project=destination/('project.json' if family=='cdr' else 'pll.project.json')
        config=destination/('bridges.json' if family=='cdr' else 'pll.bridges.json')
        deck=destination/('testbench.cir' if family=='cdr' else 'pll.cir')
        if family=='cdr': solver=destination/'execution/solver-nominal.json'
        else: policy=destination/'closed_loop_policy.json'
        horizon=4096000000 if family=='cdr' else 40000000000
    job=capture_job(load_project(project),config.read_bytes(),deck.read_bytes(),policy.read_bytes() if policy else None,
                    solver.read_bytes() if solver else None,horizon,destination/'unused-result',definition['id'],
                    config_path=config,deck_path=deck,policy_path=policy,solver_profile_path=solver,event_engine='python',
                    probe_plan_bytes=plan.read_bytes() if plan else None,probe_plan_path=plan,
                    recording_policy_bytes=recording.read_bytes() if recording else None,recording_policy_path=recording)
    prepared=prepare_mixed(job)
    if prepared.physical_program is None: raise ValueError('case unsupported by native worker')
    raw=write_job_bundle(destination/'raw',job)
    bundle=write_prepared_bundle(destination/'prepared',prepared,nonce=job.nonce)
    args=['simulate','--project',str(project),'--bridges',str(config),'--testbench',str(deck),'--until-tick',str(horizon)]
    for flag,path in (('--solver-profile',solver),('--numerical-policy',policy),('--probe-plan',plan),('--recording-policy',recording)):
        if path: args.extend((flag,str(path)))
    scientific=list(SCIENTIFIC)
    if family=='source-cross': scientific+=['source-cross-baseline.json','source-cross-notifications.ndjson']
    if family=='cdr': scientific+=['cdr-events.ndjson','cdr-vctrl.ndjson']
    if plan: scientific+=['probe-observations.ndjson.gz']
    # Original fixture and oracle code identities are bound independently at freeze.
    fixture_files={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest()
                   for p in sorted(fixture.rglob('*')) if p.is_file() and '__pycache__' not in p.parts and p.suffix!='.pyc'}
    case=record('case',**definition,fixture_id=str(fixture.relative_to(ROOT)),inputs=str(destination),raw_bundle=str(raw),prepared_bundle=str(bundle),
        cli_args=args,inventory=inventory(destination),fixture_inventory=fixture_files,until_tick=horizon,
        tick_period_seconds=stamp(prepared.runtime.tick_period_seconds),max_step_seconds=stamp(prepared.backend.max_step_seconds),
        event_time_tolerance_seconds=stamp(prepared.runtime.event_time_tolerance_seconds),production_seconds=prepared.backend.wall_timeout_seconds,
        cli_seconds=120 if family=='rc' else 900 if family=='source-cross' else 2400,validation_seconds=600,
        rss_cap_bytes=536870912 if family=='cp-pll' else None,scientific_files=scientific,
        provenance_files=['manifest.json']+(['probe-recording.json'] if plan else []))
    validate_case(case)
    return case


def validate_case(case: dict) -> None:
    validate('case',case)
    if type(case['index']) is not int or not 0<=case['index']<16: raise ValueError('invalid case index')
    definition=case_definitions()[case['index']]
    if any(case[k]!=v for k,v in definition.items()): raise ValueError('fixed workload identity mismatch')
    verify_inventory(Path(case['inputs']),case['inventory'])
    prepared=read_prepared_bundle(Path(case['prepared_bundle']))
    raw=read_job_bundle(Path(case['raw_bundle']))
    job=prepared.job
    for name in ('until_tick','config_bytes','deck_bytes','policy_bytes','solver_profile_bytes','probe_plan_bytes','recording_policy_bytes','nonce','project'):
        if getattr(raw,name)!=getattr(job,name): raise ValueError('raw/prepared job mismatch: '+name)
    expected=dict(until_tick=job.until_tick,production_seconds=prepared.backend.wall_timeout_seconds,
                  tick_period_seconds=stamp(prepared.runtime.tick_period_seconds),max_step_seconds=stamp(prepared.backend.max_step_seconds),
                  event_time_tolerance_seconds=stamp(prepared.runtime.event_time_tolerance_seconds))
    if any(case[k]!=v or type(case[k]) is bool for k,v in expected.items()): raise ValueError('case differs from decoded bundle')
    expected_horizon=case['parameters'].get('horizon',4000 if case['family']=='source-cross' else 4096000000 if case['family']=='cdr' else 40000000000)
    if job.until_tick!=expected_horizon: raise ValueError('incorrect workload horizon')
    if case['production_seconds']!=(90 if case['family']=='rc' else 120 if case['family']=='source-cross' else 1800):
        raise ValueError('production deadline changed')
    if case['rss_cap_bytes']!=(536870912 if case['family']=='cp-pll' else None): raise ValueError('RSS cap changed')
    expected_outer=120 if case['family']=='rc' else 900 if case['family']=='source-cross' else 2400
    if type(case['cli_seconds']) not in (int,float) or case['cli_seconds']!=expected_outer or type(case['validation_seconds']) not in (int,float) or case['validation_seconds']!=600:
        raise ValueError('case validation or outer deadline changed')
    args=['simulate','--project',str(job.project.manifest_path),'--bridges',str(job.config_path),'--testbench',str(job.deck_path),'--until-tick',str(job.until_tick)]
    for flag,path in (('--solver-profile',job.solver_profile_path),('--numerical-policy',job.policy_path),('--probe-plan',job.probe_plan_path),('--recording-policy',job.recording_policy_path)):
        if path: args.extend((flag,str(path)))
    if case['cli_args']!=args: raise ValueError('case CLI differs from captured job')
    expected_scientific=list(SCIENTIFIC)
    if case['family']=='source-cross': expected_scientific+=['source-cross-baseline.json','source-cross-notifications.ndjson']
    if case['family']=='cdr': expected_scientific+=['cdr-events.ndjson','cdr-vctrl.ndjson']
    if job.probe_plan_bytes is not None: expected_scientific+=['probe-observations.ndjson.gz']
    if case['scientific_files']!=expected_scientific: raise ValueError('scientific file obligations changed')
    if case['provenance_files']!=['manifest.json']+(['probe-recording.json'] if job.probe_plan_bytes is not None else []): raise ValueError('provenance obligations changed')
    for path,content in [(src.path,src.content) for src in job.project.sources]+[(job.config_path,job.config_bytes),(job.deck_path,job.deck_bytes),(job.policy_path,job.policy_bytes),(job.solver_profile_path,job.solver_profile_bytes),(job.probe_plan_path,job.probe_plan_bytes),(job.recording_policy_path,job.recording_policy_bytes)]:
        if path is not None and Path(path).read_bytes()!=content: raise ValueError('live CLI input differs from captured bytes')
    _validate_recording(job,case)
    _validate_fixture(job,case)



def capture(destination: Path, *, repo: Path, cp_pll_sources: Path, before: str, after: str) -> Path:
    cp_pll_sources=_external(cp_pll_sources)
    destination=Path(destination).absolute(); destination.mkdir()
    cases=[prepare_case(d,destination/d['id'],cp_pll_sources=cp_pll_sources) for d in case_definitions()]
    snapshots=controls.capture(repo,before,after,destination/'controls')
    path=destination/'capture.json'
    write_new(path,record('capture',cases=cases,controls=snapshots,inventory=inventory(destination),dependencies=controls.dependencies()))
    return path


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    for flag in ('output','cp-pll-sources','shipping-before','shipping-after'): parser.add_argument('--'+flag,required=True)
    args=parser.parse_args(argv)
    try:
        capture(Path(args.output),repo=ROOT,cp_pll_sources=Path(args.cp_pll_sources),before=args.shipping_before,after=args.shipping_after)
        return 0
    except (OSError,ValueError) as exc:
        print(str(exc)); return 2


def _validate_recording(job,case):
    parameters=case['parameters']
    expected_recording=bool(parameters.get('probes',0) or parameters.get('recording',False))
    if (job.probe_plan_bytes is not None)!=expected_recording:
        raise ValueError('fixed recording obligation differs from captured job')
    if not expected_recording: return
    plan=json.loads(job.probe_plan_bytes)['probe_plan']
    if case['family']=='rc':
        expected={(f'top.x{i}','event_value') for i in range(parameters['probes'])}|{('top.out','voltage')}
    else: expected={('top.count','event_value')}
    actual=[('.'.join(segment['value'] for segment in request['selector']['segments']),request['operation']) for request in plan['requests']]
    resolved=[(source['original_selector'],probe['operation']) for probe in plan['probes'] for source in probe['selection_sources']]
    if len(actual)!=len(expected) or set(actual)!=expected or len(resolved)!=len(expected) or set(resolved)!=expected:
        raise ValueError('fixed recording selection differs from captured plan')
    policy=json.loads(job.recording_policy_bytes)
    if policy!={'schema_version':'1.0','accepted_analog_samples':case['family']=='rc'}:
        raise ValueError('fixed recording policy differs from captured job')


def _validate_fixture(job,case):
    if case['family']=='rc':
        p=case['parameters']
        with tempfile.TemporaryDirectory(prefix='amsforge-fixture-') as tmp:
            root=Path(tmp)/'expected'
            materialize(Scenario(case['id'],'mixed',p['horizon'],p['delay'],p['probes']),root)
            if len(job.project.sources)!=1 or job.project.sources[0].content!=(root/'source.vams').read_bytes() or job.config_bytes!=(root/'bridges.json').read_bytes() or job.deck_bytes!=(root/'deck.cir').read_bytes():
                raise ValueError('captured RC job differs from fixed fixture')
    elif case['family']=='source-cross':
        with tempfile.TemporaryDirectory(prefix='amsforge-cross-fixture-') as tmp:
            d=dict(parameters=dict(variant=case['parameters']['variant'],recording=False))
            project,config,deck,solver,_,_=_cross(d,Path(tmp)/'expected')
            if len(job.project.sources)!=1 or job.project.sources[0].content!=(project.parent/'source.vams').read_bytes() or job.config_bytes!=config.read_bytes() or job.deck_bytes!=deck.read_bytes() or job.solver_profile_bytes!=solver.read_bytes():
                raise ValueError('captured source-cross job differs from fixed fixture')
    elif case['family'] in ('cdr','cp-pll'):
        fixture=ROOT/'benchmarks'/('cdr' if case['family']=='cdr' else 'cp_pll')
        for source in job.project.sources:
            relative=source.path.relative_to(Path(case['inputs']))
            if (fixture/relative).exists(): expected=hashlib.sha256((fixture/relative).read_bytes()).hexdigest()
            else: expected=read_json(fixture/'external_sources.json')['files'].get(relative.as_posix())
            if source.sha256!=expected: raise ValueError('captured benchmark source differs from fixed fixture')
        expected_deck=fixture/('testbench.cir' if case['family']=='cdr' else 'pll.cir')
        expected_config=fixture/('bridges.json' if case['family']=='cdr' else 'pll.bridges.json')
        if job.deck_bytes!=expected_deck.read_bytes() or job.config_bytes!=expected_config.read_bytes(): raise ValueError('captured benchmark configuration differs from fixed fixture')
        expected_solver=(fixture/'execution/solver-nominal.json').read_bytes() if case['family']=='cdr' else None
        expected_policy=(fixture/'closed_loop_policy.json').read_bytes() if case['family']=='cp-pll' else None
        if job.solver_profile_bytes!=expected_solver or job.policy_bytes!=expected_policy: raise ValueError('benchmark numerical policy changed')


if __name__=='__main__': raise SystemExit(main())
