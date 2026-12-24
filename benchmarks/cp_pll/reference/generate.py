# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Generate independent evidence privately; never changes policy or golden data."""
import argparse
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import time
from benchmarks.cp_pll.reference.loop import simulate_reference,UNITS
from benchmarks.cp_pll.closed_loop_measure import measure_closed_loop

LOCK=dict(horizon_seconds=dict(numerator=40,denominator=10**6),window_seconds=1e-6,
          final_windows=5,frequency_ppm=100.,phase_seconds=1e-9)


def time_record(units):
    t=Fraction(units,UNITS)
    return dict(numerator=t.numerator,denominator=t.denominator)


def export(run,folder):
    folder.mkdir()
    with (folder/'edges.ndjson').open('w') as out:
        for e in run.edges:
            if e.signal!='vco':out.write(json.dumps(dict(time=time_record(e.quarter_fs),signal=e.signal,value=e.value),sort_keys=True)+'\n')
    with (folder/'voltages.ndjson').open('w') as out:
        for v in run.voltages:out.write(json.dumps(dict(time=time_record(v.quarter_fs),control=v.control,auxiliary=v.auxiliary),sort_keys=True)+'\n')
    try:measure=measure_closed_loop(folder/'edges.ndjson',folder/'voltages.ndjson',LOCK)
    except ValueError as error:measure=dict(locked=False,error=str(error))
    (folder/'measurements.json').write_text(json.dumps(measure,sort_keys=True,indent=2)+'\n')
    return measure


def compare(a,b,ma,mb,*,allow_terminal_difference=False):
    if [v.quarter_fs for v in a.voltages]!=[v.quarter_fs for v in b.voltages]:raise ValueError('observation grids differ')
    ea=[e.quarter_fs for e in a.edges if e.signal=='div'];eb=[e.quarter_fs for e in b.edges if e.signal=='div']
    if len(ea)!=len(eb) and not allow_terminal_difference:raise ValueError('divided edge count differs')
    if not ea or not eb:raise ValueError('missing divided edges')
    result=dict(control_volts=max(abs(v.control-w.control) for v,w in zip(a.voltages,b.voltages)),
       auxiliary_volts=max(abs(v.auxiliary-w.auxiliary) for v,w in zip(a.voltages,b.voltages)),
       divided_edge_seconds=max(abs(x-y)/UNITS for x,y in zip(ea,eb)),
       acquisition_seconds=None,frequency_ppm=None,activity_seconds=None,
       unmatched_divided_edges=dict(first=max(len(ea)-len(eb),0),second=max(len(eb)-len(ea),0)))
    if ma['locked'] and mb['locked']:
        result.update(acquisition_seconds=abs(ma['acquisition_seconds']-mb['acquisition_seconds']),
          frequency_ppm=max(abs(x['frequency_error_ppm']-y['frequency_error_ppm']) for x,y in zip(ma['windows'],mb['windows'])),
          activity_seconds=max(abs(x[k]-y[k]) for x,y in zip(ma['windows'],mb['windows']) for k in ('up_activity_seconds','dn_activity_seconds')))
    return result


def generate(output):
    output.mkdir(parents=True,exist_ok=False)
    sources=[Path(__file__),Path(__file__).with_name('loop.py'),Path(__file__).parents[1]/'closed_loop_measure.py']
    report=dict(schema_version='1.0',horizon_seconds=LOCK['horizon_seconds'],lock_targets=LOCK,
        source_hashes={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sources},runs={},refinement={},discrepancy=None)
    finest={}
    for continuous in (False,True):
        mode='continuous' if continuous else 'sampled';previous=None;previous_measure=None
        for ps in (20,10,5):
            start=time.monotonic()
            run=simulate_reference(horizon_seconds=Fraction(40,10**6),step_seconds=Fraction(ps,10**12),continuous_vco=continuous)
            measured=export(run,output/f'{mode}-{ps}ps')
            key=f'{mode}-{ps}ps'
            report['runs'][key]=dict(locked=measured['locked'],runtime_seconds=time.monotonic()-start,
                edges=len(run.edges),observations=len(run.voltages),measurements=measured)
            if previous is not None:report['refinement'][f'{mode}-{ps*2}-to-{ps}ps']=compare(previous,run,previous_measure,measured)
            previous,previous_measure=run,measured
            (output/'generation-progress.json').write_text(json.dumps(report,sort_keys=True,indent=2)+'\n')
            print(f'{key}: locked={measured["locked"]}, runtime={time.monotonic()-start:.2f}s',flush=True)
        finest[mode]=(previous,previous_measure)
    report['discrepancy']=compare(*[finest[m][0] for m in ('sampled','continuous')],*[finest[m][1] for m in ('sampled','continuous')],allow_terminal_difference=True)
    passed=all(r['locked'] for r in report['runs'].values())
    for value in report['refinement'].values():
        passed=passed and value['control_volts']<=1e-5 and value['divided_edge_seconds']<=2e-12
        if value['acquisition_seconds'] is not None:
            passed=passed and value['acquisition_seconds']<=20e-9 and value['frequency_ppm']<=2. and value['activity_seconds']<=1e-10
        else:passed=False
    report['reference_gate_passed']=passed
    if passed:
        for mode,filename in (('sampled','nominal.json'),('continuous','continuous.json')):
            run,measured=finest[mode]
            clock=[e for e in run.edges if e.signal=='vco']
            golden=dict(schema_version='1.0',horizon_seconds=LOCK['horizon_seconds'],
                step_seconds=dict(numerator=5,denominator=10**12),continuous_vco=run.continuous_vco,
                time_unit_seconds=dict(numerator=1,denominator=UNITS),
                edge_columns=['quarter_fs','signal','value'],
                edges=[[e.quarter_fs,e.signal,e.value] for e in run.edges if e.signal!='vco'],
                voltage_columns=['quarter_fs','control','auxiliary'],
                voltages=[[v.quarter_fs,v.control,v.auxiliary] for v in run.voltages],
                vco_summary=dict(edges=len(clock),rising_edges=sum(e.value for e in clock),
                    first_quarter_fs=clock[0].quarter_fs,last_quarter_fs=clock[-1].quarter_fs),
                source_hashes=report['source_hashes'],measurements=measured)
            (output/filename).write_text(json.dumps(golden,sort_keys=True,separators=(',',':'))+'\n')
    (output/'report.json').write_text(json.dumps(report,sort_keys=True,indent=2)+'\n')
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();report=generate(args.output)
    if not report['reference_gate_passed']:raise SystemExit('Independent reference gate failed; do not compose the product loop.')
