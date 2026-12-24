# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Compare two installed wheels with the Python engine in both arms (ADR-031 regression check)."""
import argparse
import os
from pathlib import Path
import sys
import tempfile
from amsforge.performance.codec import dumps,loads,require
from .compare import _read,_FIXED_ENV

CONFIG=Path(__file__).with_name('regression-adr031.json')


def _arm(root,digest,role):
    data=_read(root,frozen_config=CONFIG)
    require(data['environment'].get('event_engine_policy')=='python','Python engine policy in '+role+' arm')
    path=root/'loaded-code.json'
    require(path.is_file() and not path.is_symlink(),'loaded code identity in '+role+' arm')
    require(loads(path.read_bytes()).get('sha256')==digest,'expected loaded code in '+role+' arm')
    for row in data['summary']['trials']:
        engine=row['provenance'].get('event_engine')
        require(engine is None or engine.get('actual')=='python','Python engine evidence in '+role+' arm')
    return data


def compare_regression(before: Path,after: Path,*,expected: dict) -> dict:
    before,after=Path(before),Path(after)
    require(set(expected)=={'before','after'} and expected['before']!=expected['after'],'two distinct expected code identities')
    old,new=_arm(before,expected['before'],'before'),_arm(after,expected['after'],'after')
    for key in (*_FIXED_ENV,'revision','image_identity','benchmark_sources'):
        require(old['environment'][key]==new['environment'][key],'same runner environment '+key)
    require(old['logical_inputs']==new['logical_inputs'],'same workload and probe inputs')
    scenarios={}
    for base in old['summary']['groups']:
        if base['mode']!='ordinary':continue
        name=base['scenario_id']
        other=next(g for g in new['summary']['groups'] if g['scenario_id']==name and g['mode']=='ordinary')
        result={}
        for label,metric in (('wall','wall_seconds'),('rss','sampled_tree_rss_bytes')):
            b,c=(g['metrics'][metric] for g in (base,other))
            bv,cv=b['distribution']['median'],c['distribution']['median']
            limit=bv*1.05 if label=='wall' else bv+max(bv*.05,4194304)
            result[label]=dict(before=b['distribution'],after=c['distribution'],ratio=cv/bv,limit=limit,regression_pass=cv<=limit)
        result['passed']=all(result[k]['regression_pass'] for k in ('wall','rss'))
        scenarios[name]=result
    return dict(schema_version='1.0',status='success' if all(s['passed'] for s in scenarios.values()) else 'failed',
                launcher=old['environment']['launcher'],scenarios=scenarios,expected=expected,
                formulas=dict(wall_regression='C <= 1.05 * B',rss_regression='C <= B + max(0.05 * B, 4194304)'),
                limitations=['Ordinary samples are descriptive, not a population guarantee.',
                             'RSS is sampled concurrent process-tree memory, not unique memory or an exact peak.',
                             'Both arms use the Python engine; this checks shared-code regressions, not engine speed.'])


def main(argv=None)->int:
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('before','after','expected-json','output'):parser.add_argument('--'+name,type=Path,required=True)
    args=parser.parse_args(argv);temporary=None
    try:
        require(not args.output.exists() and not args.output.is_symlink(),'new output required')
        report=compare_regression(args.before,args.after,expected=loads(args.expected_json.read_bytes()))
        fd,temporary=tempfile.mkstemp(prefix='.adr031-regression-',dir=args.output.parent)
        with os.fdopen(fd,'wb') as stream:stream.write(dumps(report));stream.flush();os.fsync(stream.fileno())
        os.link(temporary,args.output,follow_symlinks=False)
        return 0 if report['status']=='success' else 1
    except (ValueError,OSError,KeyError,TypeError,StopIteration) as error:
        print('ADR-031 regression comparison: '+str(error),file=sys.stderr);return 2
    finally:
        if temporary is not None:os.unlink(temporary)


if __name__=='__main__':raise SystemExit(main())
