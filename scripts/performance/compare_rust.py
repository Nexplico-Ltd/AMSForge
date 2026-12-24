# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Fixed M7.3 comparison of same-revision explicit-engine production workloads."""
import argparse
import os
from pathlib import Path
import sys
import tempfile
from amsforge.performance.codec import dumps,loads,require
from amsforge.runtime.rust_core.provenance import validate_engine_block
from .compare import _read,_FIXED_ENV,_digest
from .engine_policy import scenario_engine,validate_actual_engine


def _engines(root,data,policy):
    env=data['environment']
    require(env.get('event_engine_policy')==policy,'explicit matrix engine policy')
    runtime=env.get('event_runtime')
    require(type(runtime) is dict and set(runtime)=={'identity','build'},'installed runtime evidence')
    validate_engine_block(runtime['identity'])
    build=runtime['build']
    required={'rustc','cargo','target','cargo_lock_sha256','source_sha256','build_requirements_sha256'}
    require(type(build) is dict and set(build)==required,'locked Rust build identity')
    require(all(type(build[k]) is str and bool(build[k]) for k in required),'Rust build identity values')
    for tool,pin in (('rustc','rustc 1.75.0'),('cargo','cargo 1.75.0')):
        require(build[tool]==pin or build[tool].startswith(pin+' '),'pinned Rust '+tool+' 1.75.0')
    require(build['target']=='x86_64-unknown-linux-gnu','pinned Rust target x86_64-unknown-linux-gnu')
    for key in ('cargo_lock_sha256','source_sha256','build_requirements_sha256'):
        require(len(build[key])==64 and all(c in '0123456789abcdef' for c in build[key]),'Rust build input digest')
    data['engine_artifact_hashes']={}
    for row in data['summary']['trials']:
        resolved=scenario_engine(policy,'event' if row['scenario_id'].startswith('event-') else 'mixed')
        require(row['provenance'].get('event_runtime')==runtime,'stable installed engine identity')
        require(row['provenance'].get('event_engine')==dict(requested=policy,resolved=resolved,actual=resolved),'trial engine selection')
        path=root/'trials'/row['id']
        data['engine_artifact_hashes'][row['id']]=dict(descriptor_sha256=_digest(path/'descriptor.json'),manifest_sha256=_digest(path/'simulation/manifest.json'))
        descriptor=loads((path/'descriptor.json').read_bytes())
        require(descriptor.get('schema_version')=='1.1' and descriptor.get('event_engine')==resolved,'actual trial engine descriptor')
        manifest=loads((path/'simulation/manifest.json').read_bytes())
        validate_actual_engine(manifest,resolved,runtime)
    return runtime


def compare_runs(control:Path,candidate:Path)->dict:
    control,candidate=Path(control),Path(candidate)
    before,after=_read(control),_read(candidate)
    for key in (*_FIXED_ENV,'revision','image_identity','benchmark_sources'):
        require(before['environment'][key]==after['environment'][key],'same installed environment '+key)
    require(_engines(control,before,'python')==_engines(candidate,after,'rust'),'same installed extension and build')
    require(before['logical_inputs']==after['logical_inputs'],'same workload and probe inputs')
    require(before['native']==after['native'],'same native solver identities')
    scenarios={}
    for base in before['summary']['groups']:
        if base['mode']!='ordinary':continue
        name=base['scenario_id']
        other=next(g for g in after['summary']['groups'] if g['scenario_id']==name and g['mode']=='ordinary')
        result={}
        for label,metric in (('wall','wall_seconds'),('rss','sampled_tree_rss_bytes')):
            b,c=(g['metrics'][metric] for g in (base,other))
            bv,cv=b['distribution']['median'],c['distribution']['median']
            limit=bv*1.05 if label=='wall' else bv+max(bv*.05,4194304)
            target=bv*.8 if label=='wall' and name in ('event-delay-1','event-horizon-200000') else None
            result[label]=dict(control=b['distribution'],candidate=c['distribution'],ratio=cv/bv,
                regression_limit=limit,regression_pass=cv<=limit,target_limit=target,
                target_pass=None if target is None else cv<=target,
                coverage=dict(control=b['availability_counts'],candidate=c['availability_counts']),
                limitations=sorted(set(b['limitations']+c['limitations'])))
        result['engines']=dict(control='python',candidate=scenario_engine('rust','event' if name.startswith('event-') else 'mixed'))
        result['passed']=all(v['regression_pass'] and v['target_pass'] is not False for k,v in result.items() if k in ('wall','rss'))
        scenarios[name]=result
    return dict(schema_version='1.0',status='success' if all(s['passed'] for s in scenarios.values()) else 'failed',
                launcher=before['environment']['launcher'],scenarios=scenarios,
                formulas=dict(dense_target='C <= 0.80 * B',wall_regression='C <= 1.05 * B',rss_regression='C <= B + max(0.05 * B, 4194304)'),
                control={k:v for k,v in before.items() if k!='summary'},candidate={k:v for k,v in after.items() if k!='summary'},
                limitations=['Five ordinary samples are descriptive, not a population guarantee.',
                             'RSS is sampled concurrent process-tree memory, not unique memory or an exact peak.',
                             'Mixed candidate scenarios explicitly execute Python; no mixed Rust acceleration is claimed.',
                             'This comparison validates measurement evidence; semantic qualification remains separate.'])


def main(argv=None)->int:
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('control','candidate','output'):parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args(argv);temporary=None
    try:
        require(not args.output.exists() and not args.output.is_symlink(),'new output required')
        report=compare_runs(args.control,args.candidate)
        fd,temporary=tempfile.mkstemp(prefix='.m73-comparison-',dir=args.output.parent)
        with os.fdopen(fd,'wb') as stream:stream.write(dumps(report));stream.flush();os.fsync(stream.fileno())
        os.link(temporary,args.output,follow_symlinks=False)
        return 0 if report['status']=='success' else 1
    except (ValueError,OSError,KeyError,TypeError,StopIteration) as e:
        print('Rust performance comparison: '+str(e),file=sys.stderr);return 2
    finally:
        if temporary is not None:os.unlink(temporary)


if __name__=='__main__':raise SystemExit(main())
