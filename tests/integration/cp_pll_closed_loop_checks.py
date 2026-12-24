# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Independent benchmark normalization/correlation; no production imports."""
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path
from benchmarks.cp_pll.closed_loop_measure import measure_closed_loop

ROOT=Path(__file__).parents[2]/'benchmarks/cp_pll'
HORIZON=Fraction(40,10**6)


def digest(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as source:
        for chunk in iter(lambda:source.read(1024*1024),b''):h.update(chunk)
    return h.hexdigest()


def rows(path):
    with Path(path).open() as source:
        for line in source:yield json.loads(line)


def stamp(t):return dict(numerator=t.numerator,denominator=t.denominator)


def normalize(output):
    output=Path(output);mapping=json.loads((output/'origin-map.json').read_text())
    selected={'reference_clock':'ref','vco_clock':'vco','feedback_clock':'div','up':'up','dn':'dn'}
    names={s['symbol']:selected[s['qualified'].split('.')[-1]] for s in mapping['symbols'] if s['qualified'] in {'pll_top.'+n for n in selected}}
    levels={n:0 for n in selected.values()}
    with (output/'edges-normalized.ndjson').open('w') as target:
        for r in rows(output/'assignments.ndjson'):
            if r['target'] not in names:continue
            name=names[r['target']];value=r['value']
            if value==levels[name]:continue
            levels[name]=value
            target.write(json.dumps(dict(time=r['time'],signal=name,value=value),sort_keys=True)+'\n')
    # Solver callbacks are resampled on the same 1 ns observation grid as the reference.
    previous=None;grid=Fraction(0);count=0
    with (output/'voltages-normalized.ndjson').open('w') as target:
        for r in rows(output/'voltages.ndjson'):
            t=Fraction(**r['time']);values=r['voltages']
            pair=(values['v(cp_out)'],values['v(auxiliary)'])
            if any(not math.isfinite(v) for v in pair):raise ValueError('nonfinite solver observation')
            if previous is not None and t<previous[0]:raise ValueError('solver observation moved backwards')
            if previous is None:
                if t!=0:raise ValueError('missing zero operating point')
                previous=(t,pair)
            if t>HORIZON and float(t-HORIZON)<=1024*math.ulp(float(HORIZON)):t=HORIZON
            while grid<=t and grid<=HORIZON:
                if t==previous[0]:interpolated=pair
                else:
                    fraction=float((grid-previous[0])/(t-previous[0]))
                    interpolated=tuple(a+fraction*(b-a) for a,b in zip(previous[1],pair))
                target.write(json.dumps(dict(time=stamp(grid),control=interpolated[0],auxiliary=interpolated[1]),sort_keys=True)+'\n')
                count+=1;grid+=Fraction(1,10**9)
            previous=(t,pair)
    if count!=40001:raise ValueError('incomplete 40 us observation grid')


def correlate(edges,voltages,policy):
    measured=measure_closed_loop(edges,voltages,policy)
    golden=json.loads((ROOT/'reference/golden/nominal.json').read_text())
    unit=Fraction(**golden['time_unit_seconds']);budget=policy['loop']['correlation']
    observed={n:[] for n in ('ref','div','up','dn')};expected={n:[] for n in observed}
    for r in rows(edges):
        if r['signal'] in observed:observed[r['signal']].append((Fraction(**r['time']),r['value']))
    for tick,name,value in golden['edges']:expected[name].append((tick*unit,value))
    max_edge=0.
    for name in expected:
        if len(observed[name])!=len(expected[name]):raise ValueError('correlation edge count differs: '+name)
        for (a,av),(b,bv) in zip(observed[name],expected[name]):
            error=abs(float(a-b))
            if av!=bv or (name=='div' and error>budget['divided_edge_seconds']) or (name=='ref' and error!=0.):raise ValueError('correlation edge budget exceeded: '+name)
            if name=='div':max_edge=max(max_edge,error)
    max_control=0.;observations=iter(rows(voltages))
    for tick,v,w in golden['voltages']:
        row=next(observations,None)
        if row is None or Fraction(**row['time'])!=tick*unit:raise ValueError('correlation observation grid differs')
        for key,reference in (('control',v),('auxiliary',w)):
            difference=abs(row[key]-reference)
            if difference>budget['control_volts']['absolute']+budget['control_volts']['relative']*abs(reference):raise ValueError('correlation voltage budget exceeded')
            max_control=max(max_control,difference)
    if next(observations,None) is not None:raise ValueError('extra correlation voltage observation')
    reference=golden['measurements'];freq=0.;activity=0.
    for a,b in zip(measured['windows'],reference['windows']):
        difference=abs(a['frequency_error_ppm']-b['frequency_error_ppm']);freq=max(freq,difference)
        if difference>budget['mean_frequency_ppm']:raise ValueError('correlation frequency budget exceeded')
        for k in ('up_activity_seconds','dn_activity_seconds'):
            difference=abs(a[k]-b[k]);activity=max(activity,difference)
            if difference>budget['activity_seconds']:raise ValueError('correlation activity budget exceeded')
    acquisition=abs(measured['acquisition_seconds']-reference['acquisition_seconds'])
    if acquisition>budget['acquisition_seconds']:raise ValueError('correlation acquisition budget exceeded')
    return dict(measurements=measured,maximum_control_error_volts=max_control,maximum_edge_error_seconds=max_edge,
       maximum_frequency_error_ppm=freq,maximum_activity_error_seconds=activity,acquisition_error_seconds=acquisition)


def compare_runs(a,b,policy):
    budget=policy['loop']['correlation'];maximum=0.
    ra=list(rows(Path(a)/'voltages-normalized.ndjson'));rb=list(rows(Path(b)/'voltages-normalized.ndjson'))
    if len(ra)!=len(rb):raise ValueError('convergence grid length differs')
    for x,y in zip(ra,rb):
        if x['time']!=y['time']:raise ValueError('convergence observation time differs')
        for name in ('control','auxiliary'):
            error=abs(x[name]-y[name]);maximum=max(maximum,error)
            if error>budget['control_volts']['absolute']+budget['control_volts']['relative']*abs(y[name]):raise ValueError('solver timestep convergence voltage failed')
    ea=[r for r in rows(Path(a)/'edges-normalized.ndjson') if r['signal']=='div'];eb=[r for r in rows(Path(b)/'edges-normalized.ndjson') if r['signal']=='div']
    if len(ea)!=len(eb):raise ValueError('solver timestep convergence edge count failed')
    for x,y in zip(ea,eb):
        if x['value']!=y['value'] or abs(float(Fraction(**x['time'])-Fraction(**y['time'])))>budget['divided_edge_seconds']:raise ValueError('solver timestep convergence edge failed')
    return dict(maximum_voltage_change_volts=maximum)
