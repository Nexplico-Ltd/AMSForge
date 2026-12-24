# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""ADR-031 engine comparison: event gates are unchanged, mixed wall ratios are only reported."""
import argparse
import math
import os
from pathlib import Path
import statistics
import sys
import tempfile
from amsforge.performance.codec import dumps,loads,require
from .compare import _read,_FIXED_ENV,_digest
from .compare_rust import _engines
from .engine_policy import scenario_engine

DENSE=('event-delay-1','event-horizon-200000')
CONFIGS={'baseline':Path(__file__).with_name('baseline-adr031.json'),'event-compat':Path(__file__).with_name('event-compat-adr031.json')}
IDENTITY_FILES=('events.ndjson','assignments.ndjson','synchronization.ndjson','sampled-voltages.ndjson','voltages.ndjson','probe-observations.ndjson.gz')


def mann_whitney_p(less: list[float], greater: list[float]) -> float:
    """One-sided p that `less` is stochastically smaller (normal approximation, tie corrected)."""
    n,m=len(less),len(greater)
    require(n>0 and m>0,'non-empty samples')
    pooled=sorted((v,0) for v in less)+sorted((v,1) for v in greater)
    pooled.sort(key=lambda item:item[0])
    ranks=[0.0]*len(pooled);ties=0;i=0
    while i<len(pooled):
        j=i
        while j+1<len(pooled) and pooled[j+1][0]==pooled[i][0]:j+=1
        for k in range(i,j+1):ranks[k]=(i+j)/2+1
        count=j-i+1;ties+=count**3-count;i=j+1
    u=sum(rank for rank,(_,group) in zip(ranks,pooled) if group==0)-n*(n+1)/2
    mean=n*m/2
    variance=n*m/12*((n+m+1)-ties/((n+m)*(n+m-1))) if n+m>1 else 0
    if variance<=0:return 0.5
    z=(u-mean+0.5)/math.sqrt(variance)
    return 0.5*math.erfc(-z/math.sqrt(2))


def _walls(data,name):
    rows=[r for r in data['summary']['trials'] if r['scenario_id']==name and r['mode']=='ordinary' and not r['warmup']]
    return [r['metrics']['wall_seconds']['value'] for r in sorted(rows,key=lambda r:r['repetition'])]


def _identity(control,candidate,name,repetitions):
    """Every ordinary sample of both arms must produce byte-identical trace artifacts."""
    require(len(repetitions)>0,'ordinary repetitions')
    for repetition in repetitions:
        first=[root/'trials'/f'{name}-ordinary-{repetition}'/'simulation' for root in (control,candidate)]
        if not all((directory/'events.ndjson').is_file() for directory in first):return False
        for file in IDENTITY_FILES:
            present=[(directory/file).is_file() for directory in first]
            if any(present) and (not all(present) or _digest(first[0]/file)!=_digest(first[1]/file)):return False
    return True


def compare_runs(control: Path,candidate: Path,*,config: Path) -> dict:
    control,candidate,config=Path(control),Path(candidate),Path(config)
    before,after=_read(control,frozen_config=config),_read(candidate,frozen_config=config)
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
        mixed=name.startswith('mixed-')
        result={}
        for label,metric in (('wall','wall_seconds'),('rss','sampled_tree_rss_bytes')):
            b,c=(g['metrics'][metric] for g in (base,other))
            bv,cv=b['distribution']['median'],c['distribution']['median']
            limit=bv*1.05 if label=='wall' else bv+max(bv*.05,4194304)
            target=bv*.8 if label=='wall' and name in DENSE else None
            result[label]=dict(control=b['distribution'],candidate=c['distribution'],ratio=cv/bv,
                regression_limit=limit,regression_pass=cv<=limit,target_limit=target,
                target_pass=None if target is None else cv<=target,
                coverage=dict(control=b['availability_counts'],candidate=c['availability_counts']),
                limitations=sorted(set(b['limitations']+c['limitations'])))
        walls=(_walls(before,name),_walls(after,name))
        require(len(walls[0])==len(walls[1])>0,'paired ordinary samples')
        ratios=[c/b for b,c in zip(*walls)]
        result.update(gated_wall=not mixed,pair_ratios=ratios,pair_ratio_median=statistics.median(ratios),
                      mann_whitney_p=mann_whitney_p(walls[1],walls[0]),output_identity=_identity(control,candidate,name,sorted(r['repetition'] for r in before['summary']['trials'] if r['scenario_id']==name and r['mode']=='ordinary' and not r['warmup'])),
                      engines=dict(control='python',candidate=scenario_engine('rust','mixed' if mixed else 'event')))
        gates=[result['rss']['regression_pass'],result['output_identity']]
        if not mixed:gates+=[result['wall']['regression_pass'],result['wall']['target_pass'] is not False]
        result['passed']=all(gates)
        scenarios[name]=result
    return dict(schema_version='1.0',status='success' if all(s['passed'] for s in scenarios.values()) else 'failed',
                launcher=before['environment']['launcher'],scenarios=scenarios,
                formulas=dict(dense_target='C <= 0.80 * B',wall_regression='C <= 1.05 * B (event scenarios only)',
                              rss_regression='C <= B + max(0.05 * B, 4194304)'),
                control={k:v for k,v in before.items() if k!='summary'},candidate={k:v for k,v in after.items() if k!='summary'},
                limitations=['Ordinary samples are descriptive, not a population guarantee.',
                             'RSS is sampled concurrent process-tree memory, not unique memory or an exact peak.',
                             'Mixed scenarios run Python in both arms (ADR-031): their wall ratio is a noise control, not a gate.',
                             'Pair ratios and the Mann-Whitney p value are informational and never gate.',
                             'Output identity covers the listed trace artifacts of every ordinary sample; manifests are validated by engine evidence and the correctness suites.'])


def main(argv=None)->int:
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('control','candidate','output'):parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--config',choices=sorted(CONFIGS),required=True)
    args=parser.parse_args(argv);temporary=None
    try:
        require(not args.output.exists() and not args.output.is_symlink(),'new output required')
        report=compare_runs(args.control,args.candidate,config=CONFIGS[args.config])
        fd,temporary=tempfile.mkstemp(prefix='.adr031-comparison-',dir=args.output.parent)
        with os.fdopen(fd,'wb') as stream:stream.write(dumps(report));stream.flush();os.fsync(stream.fileno())
        os.link(temporary,args.output,follow_symlinks=False)
        return 0 if report['status']=='success' else 1
    except (ValueError,OSError,KeyError,TypeError,StopIteration) as error:
        print('ADR-031 engine comparison: '+str(error),file=sys.stderr);return 2
    finally:
        if temporary is not None:os.unlink(temporary)


if __name__=='__main__':raise SystemExit(main())
