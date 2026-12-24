# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Windowed CDR measurements from established binary state and actual Vctrl."""
from bisect import bisect_left
from fractions import Fraction

from .jsonio import exact_time, finite, require
from .model import CDRRun, ReferenceBundle

PRIORITY=dict(input_data=0,sliced_data=1,recovered_clock=2,recovered_data=3,up=4,dn=4)


def _activity(events, signal, start, end):
    level=0;since=Fraction(0);high=Fraction(0);count=0
    for time,name,value in events:
        if name!=signal:
            continue
        if level:
            high+=max(Fraction(0),min(time,end)-max(since,start))
        if value and start<=time<end:
            count+=1
        level=value;since=time
    if level:
        high+=max(Fraction(0),end-max(since,start))
    return count,float(high)


def measure_cdr_run(run: CDRRun, reference: ReferenceBundle) -> dict:
    policy=reference.policy;timing=policy['timing']
    ui=exact_time(timing['ui_seconds'],'UI');horizon=exact_time(timing['horizon_seconds'],'horizon')
    require(ui>0 and horizon>0 and horizon%ui==0,'invalid measurement horizon')
    total=int(horizon/ui);window_bits=timing['window_bits'];steady=timing['steady_state_windows']
    persistence=timing['acquisition_persistence_windows'];latency=timing['pipeline_delay_bits']
    require(all(type(x) is int for x in (window_bits,steady,persistence,latency)) and
            window_bits>0 and steady>0 and persistence>0 and latency>=0 and total%window_bits==0,
            'invalid measurement windows')
    count=total//window_bits
    require(count>=max(steady,persistence),'insufficient measurement windows')
    require(len(reference.stimulus)==total,'incomplete stimulus')
    bits=[]
    for i,row in enumerate(reference.stimulus):
        require(exact_time(row.get('time'),'stimulus time')==i*ui and type(row.get('index')) is int and row['index']==i and
                type(row.get('value')) is int and row['value'] in (0,1),'invalid stimulus index, time or bit')
        finite(row.get('voltage'),'stimulus voltage');bits.append(row['value'])
    require(len(run.vctrl)==total+1,'incomplete Vctrl waveform grid')
    controls=[]
    for i,row in enumerate(run.vctrl):
        require(exact_time(row.get('time'),'Vctrl time')==i*ui,'missing, duplicate or shifted Vctrl grid')
        controls.append(float(finite(row.get('vctrl_volts'),'Vctrl voltage')))
    levels={};events=[];rising=[];falling=[];recovered=[];input_changes=[];sliced_changes=[]
    previous=Fraction(0);last_priority=-1;clock_time=None;started=set()
    for i,row in enumerate(run.events):
        label=f'cdr-events.ndjson:{i+1}'
        time=exact_time(row.get('time'),label);name=row.get('signal');value=row.get('value');operation=row.get('operation')
        require(name in PRIORITY and type(value) is int and value in (0,1),f'{label}: invalid binary signal')
        require(previous<=time<=horizon,f'{label}: backward or out-of-range event')
        require(operation in ('initializer','assignment'),f'{label}: unknown operation')
        if time!=previous:last_priority=-1
        previous=time
        if operation=='initializer':
            require(time==0 and name not in levels and name not in started,f'{label}: duplicate or late initializer')
            levels[name]=value
            if name=='input_data':input_changes.append((time,value))
            elif name=='sliced_data':sliced_changes.append((time,value))
            else:require(value==0,f'{label}: unsupported initial {name} level')
            continue
        started.add(name)
        old=levels.get(name)
        if old is None:
            require(time==0,f'{label}: missing initial {name} baseline')
            levels[name]=value
            if name=='input_data':input_changes.append((time,value))
            elif name=='sliced_data':sliced_changes.append((time,value))
            else:require(value==0,f'{label}: unsupported initial {name} level')
            continue
        require(name=='recovered_data' or old!=value,f'{label}: duplicate {name} event level')
        require(PRIORITY[name]>=last_priority,f'{label}: invalid same-time event order')
        last_priority=PRIORITY[name]
        if name in ('input_data','sliced_data'):
            require(clock_time!=time,f'{label}: data follows simultaneous clock edge')
            (input_changes if name=='input_data' else sliced_changes).append((time,value))
        elif name=='recovered_clock':
            clock_time=time
            (rising if value else falling).append(time)
        elif name=='recovered_data':recovered.append((time,value))
        levels[name]=value
        events.append((time,name,value))
    require(set(levels)==set(PRIORITY),'missing CDR signal baseline')
    require(rising and falling and [time for time,_ in recovered]==rising,'missing, duplicate or mismatched recovered decision/clock edge')
    for changes,label in ((input_changes,'input'),(sliced_changes,'sliced')):
        expected=[(Fraction(0),bits[0]),*((i*ui,bits[i]) for i in range(1,total) if bits[i]!=bits[i-1])]
        # Initialization and time-zero source settling can create several records;
        # retain the final established value at each recorded time.
        collapsed={time:value for time,value in changes if time<horizon}
        require(list(collapsed.items())==expected,f'{label} events do not match frozen stimulus state')
    phase_pairs=[]
    for i in range(1,total):
        if bits[i]==bits[i-1]:continue
        time=i*ui;pos=bisect_left(falling,time)
        candidates=falling[max(0,pos-1):min(len(falling),pos+1)]
        require(candidates,'missing phase pairing edge')
        edge=min(candidates,key=lambda t:(abs(t-time),t))
        phase_pairs.append((time,edge-time))
    frequency_limit=finite(policy['lock']['frequency_ppm'],'frequency limit')
    phase_limit=finite(policy['lock']['phase_peak_ui'],'phase lock limit')
    pairing_limit=finite(policy['phase']['max_pairing_ui'],'phase pairing limit')
    require(min(frequency_limit,phase_limit,pairing_limit)>=0,'negative measurement limit')
    windows=[]
    for i in range(count):
        start=i*window_bits*ui;end=(i+1)*window_bits*ui
        edges=rising[bisect_left(rising,start):bisect_left(rising,end)]
        require(len(edges)>=2,'insufficient recovered clock edges in window')
        frequency=(len(edges)-1)/float(edges[-1]-edges[0]);ppm=(frequency*float(ui)-1)*1e6
        phases=[float(delta) for time,delta in phase_pairs if start<=time<end]
        require(phases,'missing data transitions in measurement window')
        peak=max(map(abs,phases));up_count,up_duration=_activity(events,'up',start,end);dn_count,dn_duration=_activity(events,'dn',start,end)
        windows.append(dict(start_seconds=float(start),end_seconds=float(end),frequency_error_ppm=ppm,
                            phase_peak_seconds=peak,phase_bias_seconds=sum(phases)/len(phases),
                            up_pulses=up_count,dn_pulses=dn_count,up_high_seconds=up_duration,dn_high_seconds=dn_duration,
                            locked=abs(ppm)<=frequency_limit and peak<=phase_limit*float(ui) and peak<=pairing_limit*float(ui)))
    locked=all(w['locked'] for w in windows[-persistence:]);acquisition=None
    if locked:
        first=count
        for i in range(count-1,-1,-1):
            if not windows[i]['locked']:break
            first=i
        acquisition=first*window_bits*ui
    decisions=[]
    if acquisition is not None:
        for time,value in recovered:
            if time<acquisition or time>=horizon:continue
            index=int(time/ui)-latency
            require(0<=index<total,'recovered decision outside stimulus range')
            decisions.append(value==bits[index])
    tail_start=(count-steady)*window_bits*ui
    phases=[float(delta) for time,delta in phase_pairs if time>=tail_start]
    recovery=dict(compared_bits=len(decisions),bit_errors=decisions.count(False),correct_fraction=sum(decisions)/len(decisions) if decisions else 0.0)
    if not locked:recovery['reason']='DUT did not acquire lock; postlock correctness is unavailable'
    return dict(locked=locked,acquisition_seconds=float(acquisition) if acquisition is not None else None,windows=windows,
                steady_state_frequency_error_ppm=sum(w['frequency_error_ppm'] for w in windows[-steady:])/steady,
                phase_error=dict(peak_seconds=max(map(abs,phases)),bias_seconds=sum(phases)/len(phases)),
                control=dict(final_volts=controls[-1],minimum_volts=min(controls),maximum_volts=max(controls),trajectory_volts=controls),
                activity=dict(up_pulses=sum(w['up_pulses'] for w in windows),dn_pulses=sum(w['dn_pulses'] for w in windows),
                              up_high_seconds=sum(w['up_high_seconds'] for w in windows),dn_high_seconds=sum(w['dn_high_seconds'] for w in windows)),
                recovered_data=recovery,units=dict(time='seconds',voltage='volts',frequency_error='ppm'))
