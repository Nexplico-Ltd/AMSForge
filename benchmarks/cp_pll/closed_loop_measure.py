# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Independent strict trace measurements with explicit seconds/volts/ppm units."""
from bisect import bisect_left
from fractions import Fraction
import json
import math
from pathlib import Path


def _rows(path):
    previous=Fraction(-1)
    with Path(path).open() as stream:
        for line in stream:
            line=line.rstrip("\r\n")
            if not line:raise ValueError('blank trace record')
            try:
                row=json.loads(line,parse_constant=lambda value: (_ for _ in ()).throw(ValueError('nonfinite JSON')))
                time=row['time']
                if set(time)!= {'numerator','denominator'} or any(type(v) is not int for v in time.values()):raise ValueError('invalid exact time')
                t=Fraction(**time)
            except (KeyError,TypeError,json.JSONDecodeError,ZeroDivisionError) as exc:raise ValueError('corrupt trace record') from exc
            if t<0 or t<previous:raise ValueError('nonmonotone trace')
            previous=t
            yield t,row


def measure_closed_loop(edges_path: Path,voltages_path: Path,policy: dict) -> dict:
    reference_provenance=policy.get('reference_provenance')
    policy=policy.get('loop',{}).get('lock',policy)
    horizon=Fraction(**policy['horizon_seconds']);window=Fraction(str(policy['window_seconds']))
    if horizon!=Fraction(40,10**6) or window<=0 or horizon%window:raise ValueError('unsupported measurement horizon/windows')
    edges={name:[] for name in ('ref','div','up','dn','vco')};levels={name:0 for name in edges}
    for t,row in _rows(edges_path):
        name=row.get('signal');value=row.get('value')
        if name not in edges or type(value) is not int or value not in (0,1):raise ValueError('invalid binary edge')
        if t>horizon or value==levels[name]:raise ValueError('duplicate or out-of-range edge')
        levels[name]=value;edges[name].append((t,value))
    volts=[]
    for t,row in _rows(voltages_path):
        v,w=row.get('control'),row.get('auxiliary')
        if type(v) not in (int,float) or type(w) not in (int,float) or not math.isfinite(v) or not math.isfinite(w):raise ValueError('nonfinite voltage')
        if volts and t<=volts[-1][0]:raise ValueError('duplicate voltage time')
        volts.append((t,v,w))
    if not volts or volts[0][0]!=0 or volts[-1][0]!=horizon:raise ValueError('incomplete 40 us voltage trace')
    if not 0.<volts[-1][1]<1.8:raise ValueError('wrong restoring polarity or saturated control')
    reference=[t for t,v in edges['ref'] if v];feedback=[t for t,v in edges['div'] if v]
    if len(reference)<1000 or len(feedback)<1000:raise ValueError('missing reference/divided clock edges')
    windows=[]
    for index in range(int(horizon/window)):
        start,end=index*window,(index+1)*window
        rising=feedback[bisect_left(feedback,start):bisect_left(feedback,end)]
        if len(rising)<2:raise ValueError('constant divided clock')
        frequency=(len(rising)-1)/float(rising[-1]-rising[0])
        ppm=(frequency/50e6-1)*1e6
        phases=[]
        for t in rising:
            position=bisect_left(reference,t)
            nearest=reference[max(0,position-1):min(len(reference),position+1)]
            phases.append(min(abs(float(t-r)) for r in nearest))
        activity={}
        for name in ('up','dn'):
            total=Fraction(0);level=0;cursor=Fraction(0)
            for t,v in edges[name]:
                if level:total+=max(Fraction(0),min(t,end)-max(cursor,start))
                level=v;cursor=t
                if t>=end:break
            else:
                if level:total+=max(Fraction(0),end-max(cursor,start))
            activity[name+'_activity_seconds']=float(total)
        peak=max(phases)
        windows.append(dict(start_seconds=float(start),end_seconds=float(end),mean_frequency_hz=frequency,
            frequency_error_ppm=ppm,peak_phase_seconds=peak,locked=abs(ppm)<=policy['frequency_ppm'] and peak<=policy['phase_seconds'],**activity))
    count=policy['final_windows']
    if type(count) is not int or count<=0 or len(windows)<count:raise ValueError('invalid final lock windows')
    locked=all(w['locked'] for w in windows[-count:])
    if not locked:raise ValueError('loop is unlocked in the final measurement windows')
    acquisition=len(windows)
    for index in range(len(windows)-1,-1,-1):
        if not windows[index]['locked']:break
        acquisition=index
    return dict(locked=True,units=dict(time='seconds',voltage='volts',frequency='hertz',frequency_error='ppm'),reference_provenance=reference_provenance,acquisition_seconds=float(acquisition*window),horizon_seconds=float(horizon),
       windows=windows,final_control_volts=volts[-1][1],final_auxiliary_volts=volts[-1][2],
       minimum_control_volts=min(v for _,v,_ in volts),maximum_control_volts=max(v for _,v,_ in volts),
       reference_rising_edges=len(reference),divided_rising_edges=len(feedback))
