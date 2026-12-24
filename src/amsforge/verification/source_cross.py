# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Offline source-cross input, monitor history and deterministic runtime audit."""
from fractions import Fraction
import hashlib
from pathlib import Path

from .jsonio import capture,strict_json,records,require,exact_time,canonical_json,finite
from amsforge.project import ProjectInput,CapturedSource
from amsforge.bridges.config import parse_bridge_config,render_bridge_config
from amsforge.elaboration import elaborate_project
from amsforge.ir.build_project import build_project_ir
from amsforge.ir.codec import render_ir_json
from amsforge.ir.partition import partition_mixed_ir
from amsforge.backends.ngspice.source_cross import (
    resolve_bound_source_cross,source_cross_evidence,validate_source_cross_evidence,SourceCrossMonitorSet,
)
from amsforge.runtime.physical_time import time_record


def _sha(content):return hashlib.sha256(content).hexdigest()


def capture_source_cross_inputs(input,config,deck,policy=None,solver=None):
    """Retain original project bytes under safe logical paths."""
    require(_sha(input.manifest_content)==input.manifest_sha256,'source cross: inconsistent captured project')
    project=strict_json(input.manifest_content,'project')
    require(type(project) is dict and type(project.get('sources')) is list,'source cross: invalid project sources')
    rows={'inputs/project.json':input.manifest_content,'inputs/bridges.json':config,'inputs/testbench.cir':deck}
    logical=[]
    require(len(input.sources)==len(project['sources']),'source cross: captured source inventory')
    for logical_name,source in zip(project['sources'],input.sources):
        require(type(logical_name) is str and '\x00' not in logical_name,'source cross: invalid logical source name')
        name=Path(logical_name).as_posix()
        require(name not in logical and not Path(name).is_absolute() and '..' not in Path(name).parts,'source cross: unsafe source name')
        require(source.path.is_relative_to(input.manifest_path.parent),'source cross: resolved source outside project')
        require(_sha(source.content)==source.sha256,'source cross: captured source digest')
        logical.append(name);rows['inputs/sources/'+name]=source.content
    if policy is not None:rows['inputs/policy.json']=policy
    if solver is not None:rows['inputs/solver-profile.json']=solver
    require(all(type(v) is bytes for v in rows.values()),'source cross: missing captured bytes')
    return rows


def _rows(content,label):
    return records(content,label) if content.strip() else ()


def validate_saved_source_cross(run_dir,*,expected_job=None):
    """Verify captured execution evidence without opening original files or tools."""
    root=Path(run_dir);manifest_capture=capture(root,'manifest.json');manifest=strict_json(manifest_capture.content,'manifest')
    require(type(manifest) is dict and manifest.get('schema_version')=='1.0' and manifest.get('status')=='completed' and manifest.get('ir_schema_version')=='1.12','source cross: unsupported completed execution schema')
    engine='python'
    if 'event_engine' in manifest:
        from amsforge.runtime.rust_core.provenance import validate_engine_block
        block=validate_engine_block(manifest['event_engine'])
        if block['schema_version']=='1.0':
            require(block['protocol_version']==4,'source cross: Rust mixed execution requires protocol 4')
        engine='rust'
    if expected_job is not None:
        require(engine==expected_job.event_engine,'source cross: worker event engine differs from request')
    names=manifest.get('source_cross_artifacts')
    require(type(names) is dict and bool(names),'source cross: missing artifact inventory')
    actual={p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file() and p.relative_to(root).as_posix()!='manifest.json'}
    require(actual==set(names),'source cross: artifact inventory mismatch')
    artifacts={name:capture(root,name) for name in names}
    require(all(a.sha256==names[name] for name,a in artifacts.items()),'source cross: artifact digest mismatch')
    evidence=manifest.get('source_cross_input_evidence')
    require(type(evidence) is dict and set(evidence)=={'schema_version','artifacts'} and evidence['schema_version']=='1.0','source cross: missing input evidence')
    require(type(evidence['artifacts']) is dict and set(evidence['artifacts'])=={name for name in names if name.startswith('inputs/')} and all(names.get(name)==digest for name,digest in evidence['artifacts'].items()),'source cross: input evidence mismatch')
    required={'inputs/project.json','inputs/bridges.json','inputs/testbench.cir','model.ir.json','model.va','model.cir','origin-map.json','bridges.json','state.json','events.ndjson','assignments.ndjson','synchronization.ndjson','voltages.ndjson','source-cross-baseline.json','source-cross-notifications.ndjson','source-cross-capability.json','ngspice-runtime.cir'}
    require(required<=set(artifacts),'source cross: missing required artifact')
    project=strict_json(artifacts['inputs/project.json'].content,'captured project')
    original=Path(manifest.get('project_path',''))
    require(original.is_absolute() and '..' not in original.parts and type(project) is dict and project.get('schema_version')=='1.0' and set(project)=={'schema_version','top','sources'},'source cross: invalid project identity')
    require(type(project['sources']) is list and project['sources'] and all(type(s) is str for s in project['sources']) and len(set(project['sources']))==len(project['sources']),'source cross: invalid source inventory')
    identities=manifest.get('sources')
    require(type(identities) is list and len(identities)==len(project['sources']),'source cross: missing resolved source identities')
    sources=[]
    logical_names=set();resolved_names=set()
    for name,identity in zip(project['sources'],identities):
        require(type(name) is str and not Path(name).is_absolute() and '..' not in Path(name).parts,'source cross: unsafe logical source')
        normalized=Path(name).as_posix()
        require(normalized not in logical_names,'source cross: duplicate normalized logical source');logical_names.add(normalized)
        artifact=artifacts.get('inputs/sources/'+normalized);require(artifact is not None,'source cross: missing logical source')
        require(type(identity) is dict and set(identity)=={'path','sha256'} and type(identity['path']) is str,'source cross: invalid resolved source identity')
        path=Path(identity['path'])
        require(path.is_absolute() and '..' not in path.parts and path.is_relative_to(original.parent) and path not in resolved_names and identity['sha256']==artifact.sha256,'source cross: unsafe or duplicate resolved source')
        resolved_names.add(path);sources.append(CapturedSource(path,artifact.content,artifact.sha256))
    input=ProjectInput(project['top'],tuple(sources),original,artifacts['inputs/project.json'].sha256,artifacts['inputs/project.json'].content)
    config_bytes=artifacts['inputs/bridges.json'].content;deck=artifacts['inputs/testbench.cir'].content
    require(manifest.get('project_sha256')==input.manifest_sha256 and manifest.get('sources')==[dict(path=str(s.path),sha256=s.sha256) for s in sources] and manifest.get('bridges_sha256')==_sha(config_bytes) and manifest.get('testbench_sha256')==_sha(deck),'source cross: input identity mismatch')
    if expected_job is not None:
        require(input==expected_job.project and config_bytes==expected_job.config_bytes and deck==expected_job.deck_bytes,'source cross: worker inputs differ from parent capture')
    config_path=manifest.get('source_cross_config_path')
    require(config_path is None or type(config_path) is str and bool(config_path),'source cross: invalid configuration source identity')
    cfg=parse_bridge_config(config_bytes.decode(),config_path or 'captured-bridges.json')
    require(not cfg.bridges or config_path is not None,'source cross: missing configuration source identity')
    if expected_job is not None and cfg.bridges:
        require(config_path==str(expected_job.config_path or '<captured-bridges>'),'source cross: configuration source identity differs from parent capture')
    design=elaborate_project(input);module=build_project_ir(design,cfg)
    require(module.cross_events and render_ir_json(module).encode()==artifacts['model.ir.json'].content,'source cross: IR differs from captured source compilation')
    from amsforge.project_commands import _artifacts
    from dataclasses import replace
    rendered=_artifacts(design,module,replace(cfg,bridges=module.bridges))
    for name in ('model.va','model.cir','origin-map.json','bridges.json'):
        require(rendered[name].encode()==artifacts[name].content,'source cross: backend or origin artifact differs from source compilation')
    configs=resolve_bound_source_cross(module,cfg,deck)
    block=manifest.get('source_cross_events');require(type(block) is dict,'source cross: missing monitor evidence')
    expected=source_cross_evidence(module,configs,block.get('capability'))
    validate_source_cross_evidence(block,library_sha256=manifest.get('ngspice_shared_library_sha256'),inventory=expected['inventory'])
    cap=artifacts['source-cross-capability.json']
    require(cap.sha256==block['capability']['manifest_sha256'] and canonical_json(strict_json(cap.content,'source cross capability'))==canonical_json({k:v for k,v in block['capability'].items() if k!='manifest_sha256'}),'source cross: captured capability identity mismatch')
    for role in ('baseline','notifications'):

        ref=block[role];require(artifacts[ref['file']].sha256==ref['sha256'],'source cross: trace digest mismatch')
    if 'inputs/policy.json' in artifacts:
        require(artifacts['inputs/policy.json'].sha256==manifest.get('numerical_policy_sha256'),'source cross: policy identity mismatch')
    else:require(manifest.get('numerical_policy_sha256') is None,'source cross: missing policy capture')
    if 'ngspice_solver' in manifest:
        from amsforge.backends.ngspice.solver_evidence import validate_solver_evidence
        solver_names=('inputs/solver-profile.json','ngspice-runtime.cir','ngspice-solver-options.txt')
        require(set(solver_names)<=set(artifacts),'source cross: missing solver artifacts')
        validate_solver_evidence(manifest['ngspice_solver'],artifacts={n:artifacts[n].content for n in solver_names},original_deck=deck,max_step_seconds=cfg.max_step_seconds,save_none=True,source_cross=True)
    else:require('inputs/solver-profile.json' not in artifacts,'source cross: unexpected solver capture')
    from amsforge.backends.ngspice.runtime_deck import prepare_runtime_deck
    from amsforge.backends.ngspice.solver_profile import parse_solver_profile
    precision=parse_solver_profile(artifacts['inputs/solver-profile.json'].content) if 'inputs/solver-profile.json' in artifacts else None
    require(prepare_runtime_deck(deck,max_step_seconds=cfg.max_step_seconds,save_none=True,precision=precision,source_cross=True)==artifacts['ngspice-runtime.cir'].content,'source cross: captured native control deck mismatch')
    if expected_job is not None:
        for name,value in [('inputs/policy.json',expected_job.policy_bytes),('inputs/solver-profile.json',expected_job.solver_profile_bytes)]:
            require((artifacts[name].content if name in artifacts else None)==value,'source cross: optional worker input differs from parent capture')
    require(type(manifest.get('until_tick')) is int,'source cross: invalid horizon tick')
    horizon=cfg.tick_period_seconds*manifest['until_tick']
    require(type(manifest.get('until_tick')) is int and horizon>=0 and exact_time(manifest.get('until_seconds'),'horizon')==horizon and manifest.get('tick_period_seconds')==time_record(cfg.tick_period_seconds) and manifest.get('max_step_seconds')==time_record(cfg.max_step_seconds) and manifest.get('event_time_tolerance_seconds')==time_record(Fraction(0)),'source cross: captured timing mismatch')
    voltages=_rows(artifacts['voltages.ndjson'].content,'voltages')
    require(voltages and exact_time(voltages[0].get('time'),'baseline time')==0,'source cross: missing accepted zero baseline')
    monitors=SourceCrossMonitorSet(configs);values={c.node.casefold():voltages[0]['voltages'].get(f'v({c.node})'.casefold()) for c in configs}
    monitors.initialize(values)
    baseline=dict(schema_version='1.0',time=time_record(Fraction(0)),monitors=[dict(monitor_id=c.monitor_id,node=c.node,voltage=values[c.node.casefold()],side=monitors.states[c.monitor_id]._side or 0) for c in configs],states=[dict(symbol=s.symbol,owner_body_id=s.owner_body_id,value=s.initial_value) for s in module.cross_states])
    require(canonical_json(strict_json(artifacts['source-cross-baseline.json'].content,'baseline'))==canonical_json(baseline),'source cross: baseline differs from captured accepted state')
    notifications=[];last=(Fraction(0),voltages[0]['voltages']);observation_id=0
    for row in voltages[1:]:
        time=exact_time(row.get('time'),'voltage time');v=row.get('voltages')
        require(type(v) is dict and last[0]<=time<=horizon,'source cross: invalid accepted voltage chronology')
        if time==last[0]:
            require(v==last[1],'source cross: changed duplicate accepted voltage');continue
        observation_id+=1
        found=monitors.accept(time,{c.node.casefold():v.get(f'v({c.node})'.casefold()) for c in configs},observation_id=observation_id)
        notifications.extend(dict(time=time_record(time),monitor_id=n.monitor_id,direction=n.direction,observation_id=n.observation_id) for n in found)
        last=(time,v)
    require(canonical_json(notifications)==canonical_json(list(_rows(artifacts['source-cross-notifications.ndjson'].content,'notifications'))),'source cross: notifications differ from accepted voltage sign history')
    from .source_cross_replay import replay_source_cross
    replay_source_cross(partition_mixed_ir(module),cfg,manifest,notifications,voltages,deck,artifacts)
    if 'probe_recording' in manifest:
        block=manifest['probe_recording']
        recording_names={'probe-recording.json','probe-observations.ndjson.gz'}
        require(type(block) is dict and set(block)=={'schema_version','fingerprint','probe_plan_sha256','recording_policy_sha256','artifacts'} and block['schema_version']=='1.0','source cross: malformed recording evidence')
        require(type(block['artifacts']) is dict and set(block['artifacts'])==recording_names and all(name in artifacts and artifacts[name].sha256==block['artifacts'][name] for name in recording_names),'source cross: recording artifact identity mismatch')
        from amsforge.probes.inspection.service import prepare_inspection
        from amsforge.probes.inspection.model import InspectionQuery
        with prepare_inspection(root,InspectionQuery(limit=None)) as inspected:
            for name,digest in inspected.summary.input_digests:
                expected=manifest_capture.sha256 if name=='manifest.json' else artifacts[name].sha256
                require(digest==expected,'source cross: recording snapshot differs from captured artifacts')
            provenance=dict(inspected.summary.metadata.provenance)
            for key in ('project_sha256','probe_plan_sha256','recording_policy_sha256'):
                require(provenance.get(key)==(manifest[key] if key=='project_sha256' else block[key]),'source cross: recording provenance mismatch')
            for row in inspected.iter_rows():
                if row.observation.acquisition=='event_commit':require(row.assignment.status=='matched','source cross: recording commit differs from assignment trace')
                if row.observation.acquisition=='bridge_transfer':require(row.bridge.status=='matched','source cross: recording bridge differs from synchronization trace')
    else:
        require(not {'probe-recording.json','probe-observations.ndjson.gz'}.intersection(artifacts),'source cross: recording artifacts lack evidence')
    from .execution_evidence import validate_execution_evidence
    validate_execution_evidence(manifest)
    return dict(schema_version='1.0',status='verified',algorithm='source-cross-evidence-v1',monitors=len(configs),notifications=len(notifications),artifacts={name:a.sha256 for name,a in artifacts.items()})
