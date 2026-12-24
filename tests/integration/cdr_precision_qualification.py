# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Physical-only refinement checks; frozen reference comparisons stay unchanged."""
from fractions import Fraction
import json
import math
from pathlib import Path
import re
from amsforge.verification.model import CDRRun


def window_high_time(events, signal: str, start: Fraction, end: Fraction) -> Fraction:
    high=False;previous=start;total=Fraction(0)
    for row in events:
        if row['signal']!=signal:continue
        time=Fraction(**row['time'])
        if time<=start:
            high=bool(row['value']);continue
        if time>=end:break
        if high:total+=time-previous
        previous=time;high=bool(row['value'])
    return total+(end-previous if high else 0)


def compare_precision(nominal: CDRRun, refined: CDRRun,
                      nominal_measurements: dict, refined_measurements: dict) -> dict:
    left=nominal_measurements;right=refined_measurements;checks=[]
    def check(name,a,b,limit,units,*,condition=True):
        difference=abs(a-b)
        passed=condition and difference<=limit
        def encoded(value):
            return dict(numerator=value.numerator,denominator=value.denominator) if isinstance(value,Fraction) else value
        checks.append(dict(id=name,nominal=encoded(a),refined=encoded(b),difference=encoded(difference),
                           limit=encoded(limit),units=units,status='passed' if passed else 'failed'))
    check('acquisition',left['acquisition_seconds'] or 0.,right['acquisition_seconds'] or 0.,0.,'seconds',condition=left['locked'] and right['locked'])
    check('frequency',left['steady_state_frequency_error_ppm'],right['steady_state_frequency_error_ppm'],10.,'ppm')
    check('phase_peak',left['phase_error']['peak_seconds'],right['phase_error']['peak_seconds'],5e-12,'seconds')
    check('phase_bias',left['phase_error']['bias_seconds'],right['phase_error']['bias_seconds'],5e-12,'seconds')
    if len(nominal.vctrl)!=4097 or len(refined.vctrl)!=4097:
        raise ValueError('precision qualification: incomplete voltage grid')
    for i,(a,b) in enumerate(zip(nominal.vctrl,refined.vctrl)):
        if Fraction(**a['time'])!=Fraction(i,10**9) or Fraction(**b['time'])!=Fraction(i,10**9) or not all(math.isfinite(row['vctrl_volts']) for row in (a,b)):
            raise ValueError('precision qualification: invalid corresponding voltage sample')
        check('vctrl/'+str(i),a['vctrl_volts'],b['vctrl_volts'],100e-6,'volts')
    if len(left['windows'])!=32 or len(right['windows'])!=32:
        raise ValueError('precision qualification: incomplete activity windows')
    for i,(a,b) in enumerate(zip(left['windows'],right['windows'])):
        start=Fraction(i*128,10**9);end=start+Fraction(128,10**9)
        for signal in ('up','dn'):
            check(f'activity/{i}/{signal}_pulses',a[signal+'_pulses'],b[signal+'_pulses'],1,'pulses')
            check(f'activity/{i}/{signal}_high',window_high_time(nominal.events,signal,start,end),
                  window_high_time(refined.events,signal,start,end),Fraction(1,10**10),'seconds')
    a=left['recovered_data'];b=right['recovered_data']
    check('recovery',a['bit_errors'],b['bit_errors'],0,'bits',condition=a['bit_errors']==b['bit_errors']==0 and a['compared_bits']>=512 and b['compared_bits']>=512)
    return dict(schema_version='1.0',status='passed' if all(c['status']=='passed' for c in checks) else 'failed',checks=checks)


def write_precision_summary(path: Path, *, runs: tuple[dict,...], comparisons: dict) -> None:
    if len(runs)!=3 or [row.get('role') for row in runs]!=['nominal-1','nominal-2','refined']:
        raise ValueError('precision qualification: three ordered runs are required')
    expected=({'reltol':1e-6,'abstol':1e-12,'vntol':1e-9},)*2+({'reltol':5e-7,'abstol':5e-13,'vntol':5e-10},)
    for row,options in zip(runs,expected):
        if row.get('profile_options')!=options or not row.get('input_artifacts') or set(row.get('observations',{}))!={'cdr-events.ndjson','cdr-vctrl.ndjson'}:
            raise ValueError('precision qualification: incomplete run evidence')
        for digest in (row.get('manifest_sha256'),row.get('result_sha256'),row.get('profile_sha256'),*row['input_artifacts'].values(),*row['observations'].values()):
            if not re.fullmatch('[0-9a-f]{64}',str(digest)):raise ValueError('precision qualification: invalid run identity')
    Path(path).write_text(json.dumps(dict(schema_version='1.0',runs=runs,precision_comparison=comparisons),sort_keys=True,indent=2,allow_nan=False)+'\n')


def run_measured_simulation(arguments: list[str], output: Path) -> dict:
    import os
    import subprocess
    import sys
    from time import perf_counter
    output=Path(output);output.mkdir(parents=True,exist_ok=False)
    command=['/usr/bin/time','-v','-o',str(output/'time.txt'),sys.executable,'-m','amsforge','simulate',*arguments]
    (output/'command.json').write_text(json.dumps(command,indent=2)+'\n')
    started=perf_counter()
    run=subprocess.run(command,capture_output=True,text=True,env={**os.environ,'LC_ALL':'C'})
    elapsed=perf_counter()-started
    (output/'stdout.txt').write_text(run.stdout);(output/'stderr.txt').write_text(run.stderr)
    match=re.search(r'Maximum resident set size \(kbytes\):\s+(\d+)',(output/'time.txt').read_text())
    if match is None:raise ValueError('precision qualification: missing child peak RSS')
    result=dict(exit_code=run.returncode,wall_seconds=elapsed,max_rss_kib=int(match[1]))
    (output/'measurement.json').write_text(json.dumps(result,indent=2)+'\n')
    return result
