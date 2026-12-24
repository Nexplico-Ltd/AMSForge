# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Independent scientific checks on copies of sealed trial evidence."""
from contextlib import contextmanager
from fractions import Fraction
import math
from pathlib import Path
import signal
import threading
import time
from amsforge.performance.model import Scenario
from scripts.performance.workloads import check_semantics, records
from .storage import copy_view, inventory, verify_inventory, write_new, read_json, file_digest, digest


@contextmanager
def budget(seconds):
    if type(seconds) not in (int,float) or not math.isfinite(seconds) or seconds<=0:
        raise ValueError('validation budget must be positive')
    if threading.current_thread() is not threading.main_thread(): raise ValueError('validation requires main thread')
    start=time.monotonic()
    def expired(*args): raise TimeoutError('independent validation deadline exceeded')
    previous=signal.signal(signal.SIGALRM,expired)
    old=signal.setitimer(signal.ITIMER_REAL,seconds)
    try:
        yield start+seconds
        if time.monotonic()>=start+seconds: expired()
    finally:
        signal.setitimer(signal.ITIMER_REAL,0); signal.signal(signal.SIGALRM,previous)
        if old[0]: signal.setitimer(signal.ITIMER_REAL,max(.000001,old[0]-(time.monotonic()-start)),old[1])


def require(condition, message):
    if not condition: raise ValueError(message)


def _cross(case, view):
    variant=case['parameters']['variant']
    roots=[Fraction(**r['time']) for r in records(view/'source-cross-notifications.ndjson')]
    wanted=[Fraction(1,2*10**9)+k*Fraction(1,1001*10**6 if variant=='feedback' else 10**9) for k in range(4)]
    require(len(roots)==4 and all(abs(a-b)<=Fraction(1,10**15) for a,b in zip(roots,wanted)), 'source-cross roots differ')
    assignments=list(records(view/'assignments.ndjson'))
    require([r['value'] for r in assignments]==([1]*4 if variant=='feedback' else [1,2,3,4]),'source-cross assignments differ')
    require([Fraction(**r['time']) for r in assignments]==roots,'source-cross assignment times differ')
    require(Fraction(**read_json(view/'state.json')['final_time'])==Fraction(4,10**9),'source-cross horizon differs')
    sync=list(records(view/'synchronization.ndjson'))
    require([Fraction(**r['time']) for r in sync if r['operation']=='cross-activate']==roots,'source-cross activations differ')
    updates=[r for r in sync if r['operation']=='d2a-apply']
    if variant=='feedback':
        require(len(updates)==2 and updates[0]['value']==0. and Fraction(**updates[0]['time'])==0
                and updates[1]['value']==.01 and Fraction(**updates[1]['time'])==roots[0],'source-cross feedback differs')
    else: require(not updates,'unexpected source-cross feedback')
    return dict(status='passed',roots=[dict(numerator=t.numerator,denominator=t.denominator) for t in roots])


def _scientific(case, view, output):
    family=case['family']
    if family=='rc':
        p=case['parameters']
        return check_semantics(Scenario(case['id'],'mixed',p['horizon'],p['delay'],p['probes']),view)
    if family=='source-cross':
        from amsforge.verification.commands import run_source_cross_verify
        report=_cross(case,view)
        require(run_source_cross_verify(view,output/'saved')==0,'saved source-cross verification failed')
        return report
    if family=='cdr':
        from amsforge.verification.commands import run_verify
        require(run_verify(view,Path(case['inputs']),output/'saved')==0,'CDR reference verification failed')
        return read_json(output/'saved/verification.json')
    if family=='cp-pll':
        from tests.integration.cp_pll_closed_loop_checks import normalize, correlate
        normalize(view)
        return correlate(view/'edges-normalized.ndjson',view/'voltages-normalized.ndjson',read_json(Path(case['inputs'])/'closed_loop_policy.json'))
    raise ValueError('unknown scientific family')


def verify(case: dict, result: Path, output: Path, *, seconds: float) -> dict:
    result,output=Path(result).absolute(),Path(output).absolute()
    if result==output or result in output.parents or output in result.parents:
        raise ValueError('verification output overlaps original result')
    before=inventory(result)
    output.mkdir(parents=True)
    try:
        with budget(seconds):
            copy_view(result,output/'view')
            report=_scientific(case,output/'view',output)
            scientific={name:(digest(read_json(result/name)) if Path(name).suffix=='.json' else file_digest(result/name))
                        for name in case['scientific_files']}
            evidence=dict(case_id=case['id'],status='passed',scientific_files=scientific,report=report)
            write_new(output/'oracle.json',evidence)
    except Exception as exc:
        write_new(output/'failure.json',dict(type=type(exc).__name__,error=str(exc)))
        raise
    finally:
        verify_inventory(result,before)
    return evidence
