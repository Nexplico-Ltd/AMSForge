# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Versioned comparison records and deterministic policy, independent of results."""
from copy import deepcopy
from .storage import canonical, digest, valid_sha

FORMAT='amsforge-native-comparison'
VERSION='2.0'
ARMS=('P','H','N','shipping-before','shipping-after')
LAUNCHERS=('docker','podman')
RC=((4000000,10000,1),(4000000,1000,1),(4000000,100000,1),(4000000,10000,0),
    (4000000,10000,16),(4000000,1000,16),(8000000,10000,1),(4000000,4000000,0))
POLICY=dict(warmups=1, ordinary_trials=5, orders=['PHN','HNP','NPH','NHP','PNH'],
            wall_limit=1.05, dense_worker_limit=.80, rss_fraction=.05, rss_allowance=4194304,
            sample_interval=.01, thread_count=1, retention='validated-summary-only')
FIELDS={
    'key': 'trial_id launcher boundary case_id case_index arm warmup repeat',
    'case': 'id index family fixture_id inputs raw_bundle prepared_bundle cli_args inventory fixture_inventory until_tick tick_period_seconds max_step_seconds event_time_tolerance_seconds production_seconds cli_seconds validation_seconds rss_cap_bytes scientific_files provenance_files parameters',
    'capture': 'cases controls inventory dependencies',
    'control': 'revision repo package inventory dependencies',
    'frozen': 'mode capture policy execution prerequisites schedule inventories manifest_sha256',
    'trial': 'frozen_sha256 key command environment_sha256 status process resources wall_seconds peak_rss_bytes metric_diagnostics result_inventory result_sizes result_bytes raw_outputs_retained compact_evidence_sha256 evidence_inventory observed oracle error',
    'start': 'trial_id frozen_sha256',
    'finish': 'trial_id record_sha256',
    'stop': 'trial_id reason',
    'audit': 'frozen_sha256 mode counts cells comparisons controls issues architecture_complete correctness_qualified retained_data_policy performance_accepted',
}
BASE={'format','schema_version','kind'}


def record(kind, **fields):
    return dict(format=FORMAT, schema_version=VERSION, kind=kind, **fields)


def validate(kind: str, value: dict) -> dict:
    if (type(value) is not dict or value.get('format')!=FORMAT or value.get('schema_version')!=VERSION
            or value.get('kind')!=kind or kind not in FIELDS
            or set(value)!=BASE|set(FIELDS[kind].split())):
        raise ValueError('invalid comparison '+kind+' schema')
    canonical(value)
    if kind=='key':
        if (value['launcher'] not in LAUNCHERS or value['boundary'] not in ('worker','cli')
            or value['arm'] not in ARMS or type(value['warmup']) is not bool
            or type(value['repeat']) is not int or value['repeat'] not in range(6)
            or value['warmup']!=(value['repeat']==0)
            or type(value['case_index']) is not int or not 0<=value['case_index']<16):
            raise ValueError('invalid trial key')
        case=case_definitions()[value['case_index']]
        if value['case_id']!=case['id'] or value['trial_id']!=digest({k:v for k,v in value.items() if k!='trial_id'}):
            raise ValueError('trial identity mismatch')
    if kind=='trial':
        validate('key', value['key'])
        if value['status'] not in ('success','execution_failure','timeout','cancelled','supervision_failure',
                'identity_failure','metric_failure','validation_failure','interrupted'):
            raise ValueError('unknown trial status')
        if type(value['raw_outputs_retained']) is not bool or type(value['result_bytes']) is not int or value['result_bytes']<0:
            raise ValueError('invalid trial output retention record')
        if (type(value['result_inventory']) is not dict or type(value['result_sizes']) is not dict
                or set(value['result_inventory'])!=set(value['result_sizes'])
                or any(not valid_sha(sha) for sha in value['result_inventory'].values())
                or any(type(size) is not int or size<0 for size in value['result_sizes'].values())):
            raise ValueError('invalid trial output inventory')
        if value['compact_evidence_sha256'] is not None and not valid_sha(value['compact_evidence_sha256']):
            raise ValueError('invalid compact evidence digest')
        if value['status']=='success' and (value['raw_outputs_retained'] or value['compact_evidence_sha256'] is None):
            raise ValueError('successful trial lacks compact evidence or retained output policy')
    return value


def case_definitions() -> list[dict]:
    cases=[]
    for h,d,p in RC:
        cases.append(dict(id=f'rc-{h}-{d}-{p}', family='rc', parameters=dict(horizon=h,delay=d,probes=p)))
    for variant in ('cross-only','half-step','feedback'):
        for recorded in (False,True):
            cases.append(dict(id='source-cross-'+variant+('-recorded' if recorded else '-plain'),
                              family='source-cross',parameters=dict(variant=variant,recording=recorded)))
    cases.extend([dict(id='cdr-4096ui-nominal',family='cdr',parameters={}),
                  dict(id='cp-pll-40us-nominal-10ps',family='cp-pll',parameters={})])
    for i,c in enumerate(cases): c['index']=i
    return cases


def schedule() -> list[dict]:
    result=[]
    for launcher in LAUNCHERS:
        for boundary in ('worker','cli'):
            for c in case_definitions():
                groups=[(0, ('P','H','N'))]+[(r+1,tuple(POLICY['orders'][(r+c['index'])%5])) for r in range(5)]
                groups += [(0, ARMS[3:])]+[(r+1,ARMS[3:][::(-1 if (r+c['index'])%2 else 1)]) for r in range(5)]
                for repeat, arms in groups:
                    for arm in arms:
                        row=record('key',launcher=launcher,boundary=boundary,case_id=c['id'],
                                   case_index=c['index'],arm=arm,warmup=repeat==0,repeat=repeat)
                        row['trial_id']=digest(row)
                        result.append(row)
    return result


def validate_resources(metrics):
    import math
    units={'sampled_tree_rss_bytes':'bytes','tree_user_cpu_seconds':'seconds','tree_system_cpu_seconds':'seconds',
           'os_voluntary_context_switches':'switches','os_involuntary_context_switches':'switches'}
    if type(metrics) is not dict or set(metrics)!=set(units): return False
    for name,metric in metrics.items():
        if type(metric) is not dict or set(metric)!={'value','unit','method','scope','availability','reason'}: return False
        if metric['unit']!=units[name] or metric['availability'] not in ('available','partial','unavailable'): return False
        if any(type(metric[field]) is not str or not metric[field] for field in ('method','scope')): return False
        if metric['reason'] is not None and type(metric['reason']) is not str: return False
        value=metric['value']
        if metric['availability']=='unavailable':
            if value is not None or not metric['reason']: return False
        elif type(value) not in (int,float) or not math.isfinite(value) or value<0:
            return False
        elif metric['unit'] in ('bytes','switches') and type(value) is not int: return False
    return True
