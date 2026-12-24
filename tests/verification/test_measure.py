# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from copy import deepcopy
from dataclasses import replace
from fractions import Fraction
import json
from pathlib import Path

import pytest

from amsforge.verification.inputs import load_cdr_run
from amsforge.verification.model import CDRRun, ReferenceBundle
from amsforge.verification.reference import load_reference

ROOT=Path(__file__).resolve().parents[2]/'benchmarks/cdr'
UI=Fraction(1,10**9)


def measure(run,reference):
    from amsforge.verification.measure import measure_cdr_run
    return measure_cdr_run(run,reference)


@pytest.fixture
def small_case(tmp_path):
    from tests.benchmarks.test_cdr_measure import _fixture, POLICY
    paths=_fixture(tmp_path)
    event_rows=[json.loads(line) for line in paths[0].read_text().splitlines()]
    initial=[dict(time=dict(numerator=0,denominator=1),signal=name,value=0,operation='initializer')
             for name in ('input_data','sliced_data','recovered_clock','recovered_data','up','dn')]
    levels={row['signal']:0 for row in initial}
    rows=initial
    for row in event_rows:
        if row['signal']=='recovered_data' or row['value']!=levels[row['signal']]:
            rows.append({**row,'operation':'assignment'})
        levels[row['signal']]=row['value']
    vctrl=tuple(dict(time=row['time'],vctrl_volts=row['control']) for row in
                [json.loads(line) for line in paths[1].read_text().splitlines()])
    stimulus=tuple(json.loads(line) for line in paths[2].read_text().splitlines())
    return CDRRun({},tuple(rows),vctrl,()), ReferenceBundle(deepcopy(POLICY),stimulus,{}, {},())


def test_product_measurements_match_frozen_oracle(saved_run,tmp_path):
    from benchmarks.cdr.measure import measure_cdr
    reference=load_reference(ROOT)
    run=load_cdr_run(saved_run,reference)
    event_path=tmp_path/'events.ndjson';wave_path=tmp_path/'wave.ndjson'
    for path,rows in ((event_path,reference.golden['events']),(wave_path,reference.golden['waveforms'])):
        path.write_text(''.join(json.dumps(row)+'\n' for row in rows))
    oracle=measure_cdr(event_path,wave_path,ROOT/'stimulus.ndjson',reference.policy)
    result=measure(run,reference)
    assert result==oracle
    assert len(result['windows'])==32 and len(result['control']['trajectory_volts'])==4097
    assert result==measure(run,reference)


def test_equal_time_initializer_and_repeated_decisions(small_case):
    result=measure(*small_case)
    assert result['recovered_data']['compared_bits']==16
    assert result['recovered_data']['bit_errors']==0
    assert result['acquisition_seconds']==0.0


def test_observed_input_matches_every_stimulus_bit(small_case):
    run,reference=small_case
    rows=list(deepcopy(run.events))
    index=next(i for i,row in enumerate(rows) if row['signal']=='input_data' and Fraction(**row['time'])==UI)
    rows.pop(index)
    with pytest.raises(ValueError,match='input|stimulus'):
        measure(replace(run,events=tuple(rows)),reference)


def test_window_spanning_pulse_clipped(small_case):
    run,reference=small_case
    rows=[r for r in run.events if r['signal']!='up' or r['operation']=='initializer']
    for time,value in ((Fraction(39,10)*UI,1),(Fraction(41,10)*UI,0)):
        rows.append(dict(time=dict(numerator=time.numerator,denominator=time.denominator),signal='up',value=value,operation='assignment'))
    rows.sort(key=lambda r:Fraction(**r['time']))
    result=measure(replace(run,events=tuple(rows)),reference)
    assert result['windows'][0]['up_pulses']==1
    assert result['windows'][1]['up_pulses']==0
    assert result['windows'][0]['up_high_seconds']==pytest.approx(1e-10)
    assert result['windows'][1]['up_high_seconds']==pytest.approx(1e-10)


def test_nearest_edge_tie_uses_earlier_edge(small_case):
    run,reference=small_case
    rows=deepcopy(run.events)
    for row in rows:
        if row['signal'] in ('recovered_clock','recovered_data') and row['operation']=='assignment':
            time=Fraction(**row['time'])+UI/2
            row['time']=dict(numerator=time.numerator,denominator=time.denominator)
    priority=dict(input_data=0,sliced_data=1,recovered_clock=2,recovered_data=3,up=4,dn=4)
    rows=tuple(sorted(rows,key=lambda r:(Fraction(**r['time']),0 if r['operation']=='initializer' else 1,priority[r['signal']])))
    result=measure(replace(run,events=rows),reference)
    assert result['phase_error']['bias_seconds']==-5e-10


def test_unlocked_run_has_no_postlock_measurements(small_case):
    run,reference=small_case
    policy=deepcopy(reference.policy);policy['lock']['phase_peak_ui']=0
    rows=deepcopy(run.events)
    for row in rows:
        if row['signal'] in ('recovered_clock','recovered_data') and row['operation']=='assignment':
            time=Fraction(**row['time'])+UI/10
            row['time']=dict(numerator=time.numerator,denominator=time.denominator)
    result=measure(replace(run,events=rows),replace(reference,policy=policy))
    assert result['locked'] is False
    assert result['acquisition_seconds'] is None
    assert result['recovered_data']['compared_bits']==0
    assert result['recovered_data']['reason']


def test_locked_short_postlock_is_measured_for_failure(small_case):
    run,reference=small_case
    policy=deepcopy(reference.policy);policy['timing']['minimum_postlock_bits']=17
    result=measure(run,replace(reference,policy=policy))
    assert result['locked'] is True
    assert result['recovered_data']['compared_bits']==16


def test_horizon_updates_do_not_extend_half_open_stimulus(small_case):
    run,reference=small_case
    expected=measure(run,reference)
    rows=list(run.events)
    horizon=reference.policy['timing']['horizon_seconds']
    time=Fraction(63,4)*UI
    rows.append(dict(time=dict(numerator=time.numerator,denominator=time.denominator),signal='recovered_clock',value=0,operation='assignment'))
    for signal,value in (('input_data',0),('sliced_data',0),('recovered_clock',1),('recovered_data',0)):
        rows.append(dict(time=horizon,signal=signal,value=value,operation='assignment'))
    assert measure(replace(run,events=tuple(rows)),reference)==expected


@pytest.mark.parametrize('damage',['grid','nonfinite','decision','clock','order','baseline'])
def test_measure_rejects_missing_or_corrupt_observations(small_case,damage):
    run,reference=small_case
    events=list(deepcopy(run.events));grid=list(deepcopy(run.vctrl))
    if damage=='grid':grid.pop()
    elif damage=='nonfinite':grid[1]['vctrl_volts']=float('nan')
    elif damage=='decision':events.pop(next(i for i,r in enumerate(events) if r['signal']=='recovered_data' and r['operation']=='assignment'))
    elif damage=='clock':events.insert(8,deepcopy(next(r for r in events if r['signal']=='recovered_clock' and r['value']==1)))
    elif damage=='order':events.reverse()
    else:events=[r for r in events if r['signal']!='input_data' or r['operation']!='initializer']
    with pytest.raises(ValueError):measure(replace(run,events=tuple(events),vctrl=tuple(grid)),reference)
