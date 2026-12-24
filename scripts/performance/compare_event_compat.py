# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Compare complete frozen M7.4 matrices without relaxing historical policies."""
import argparse
import os
from pathlib import Path
import sys
import tempfile
from amsforge.performance.codec import dumps,require
from .compare import _read,_FIXED_ENV
from .compare_rust import _engines

CONFIG=Path(__file__).with_name('event-compat.json')


def compare_runs(control: Path,candidate: Path) -> dict:
    control,candidate=Path(control),Path(candidate)
    before,after=_read(control,frozen_config=CONFIG),_read(candidate,frozen_config=CONFIG)
    for key in (*_FIXED_ENV,'revision','image_identity','benchmark_sources'):
        require(before['environment'][key]==after['environment'][key],'same installed environment '+key)
    runtime=_engines(control,before,'python')
    require(runtime==_engines(candidate,after,'rust'),'same installed extension and build')
    require(runtime['identity']['protocol_version']==3,'M7.4 protocol 3')
    require(before['logical_inputs']==after['logical_inputs'],'same workload and probe inputs')
    require(before['native']==after['native'],'same native solver identities')
    scenarios={}
    for base in before['summary']['groups']:
        if base['mode']!='ordinary':continue
        name=base['scenario_id']
        other=next(g for g in after['summary']['groups'] if g['scenario_id']==name and g['mode']=='ordinary')
        result={}
        for label,metric in (('wall','wall_seconds'),('rss','sampled_tree_rss_bytes')):
            b,c=(group['metrics'][metric] for group in (base,other))
            bv,cv=b['distribution']['median'],c['distribution']['median']
            limit=bv*1.05 if label=='wall' else bv+max(bv*.05,4194304)
            result[label]=dict(control=b['distribution'],candidate=c['distribution'],ratio=cv/bv,
                regression_limit=limit,regression_pass=cv<=limit,
                coverage=dict(control=b['availability_counts'],candidate=c['availability_counts']),
                limitations=sorted(set(b['limitations']+c['limitations'])))
        result['engines']=dict(control='python',candidate='rust')
        result['passed']=all(result[k]['regression_pass'] for k in ('wall','rss'))
        scenarios[name]=result
    return dict(schema_version='1.0',status='success' if all(row['passed'] for row in scenarios.values()) else 'failed',
        launcher=before['environment']['launcher'],scenarios=scenarios,
        formulas=dict(wall_regression='C <= 1.05 * B',rss_regression='C <= B + max(0.05 * B, 4194304)'),
        control={k:v for k,v in before.items() if k!='summary'},candidate={k:v for k,v in after.items() if k!='summary'},
        limitations=['Five ordinary samples are descriptive, not a population guarantee.',
                    'RSS is sampled concurrent process-tree memory, not unique memory or an exact peak.',
                    'These are event-only workloads; no mixed or analog Rust acceleration is claimed.',
                    'Compatibility requires independent semantic evidence; a timing result alone is insufficient.'])


def main(argv=None) -> int:
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('control','candidate','output'):parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args(argv);temporary=None
    try:
        require(not args.output.exists() and not args.output.is_symlink(),'new output required')
        report=compare_runs(args.control,args.candidate)
        fd,temporary=tempfile.mkstemp(prefix='.m74-comparison-',dir=args.output.parent)
        with os.fdopen(fd,'wb') as stream:stream.write(dumps(report));stream.flush();os.fsync(stream.fileno())
        os.link(temporary,args.output,follow_symlinks=False)
        return 0 if report['status']=='success' else 1
    except (ValueError,OSError,KeyError,TypeError,StopIteration) as error:
        print('Rust compatibility performance comparison: '+str(error),file=sys.stderr);return 2
    finally:
        if temporary is not None:os.unlink(temporary)


if __name__=='__main__':raise SystemExit(main())
