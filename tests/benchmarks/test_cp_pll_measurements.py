# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from fractions import Fraction
import json
import pytest
from benchmarks.cp_pll.closed_loop_measure import measure_closed_loop


def fixtures(tmp_path,*,offset=Fraction(1,10**10),horizon=Fraction(40,10**6),period=Fraction(1,50_000_000)):
    edges=[]
    def row(t,signal,value):return dict(time=dict(numerator=t.numerator,denominator=t.denominator),signal=signal,value=value)
    t=Fraction(10,10**9)
    while t+offset<=horizon:
        edges.append(row(t,'ref',1));edges.append(row(t+offset,'div',1))
        if t+period/2<=horizon:edges.append(row(t+period/2,'ref',0))
        if t+offset+period/2<=horizon:edges.append(row(t+offset+period/2,'div',0))
        t+=period
    edges.sort(key=lambda r:Fraction(**r['time']))
    voltages=[dict(time=dict(numerator=t.numerator,denominator=t.denominator),control=.9,auxiliary=.9) for t in (Fraction(0),horizon)]
    a=tmp_path/'edges.ndjson';b=tmp_path/'voltages.ndjson'
    a.write_text(''.join(json.dumps(r)+'\n' for r in edges));b.write_text(''.join(json.dumps(r)+'\n' for r in voltages))
    return a,b,dict(horizon_seconds=dict(numerator=40,denominator=10**6),window_seconds=1e-6,final_windows=5,frequency_ppm=100.,phase_seconds=1e-9)


def test_synthetic_exact_divided_clock_passes(tmp_path):
    result=measure_closed_loop(*fixtures(tmp_path))
    assert result['locked'] and result['acquisition_seconds']==0.
    assert max(w['peak_phase_seconds'] for w in result['windows'])==pytest.approx(1e-10)


@pytest.mark.parametrize('change',['missing','constant','wrong_divider','phase','nan','short','truncated'])
def test_measurements_reject_unlocked_and_corrupt_runs(tmp_path,change):
    a,b,policy=fixtures(tmp_path,period=Fraction(1,25_000_000) if change=='wrong_divider' else Fraction(1,50_000_000),offset=Fraction(2,10**9) if change=='phase' else Fraction(1,10**10),horizon=Fraction(20,10**6) if change=='short' else Fraction(40,10**6))
    if change in ('missing','constant'):a.write_text('')
    if change=='nan':b.write_text(b.read_text().replace('0.9','NaN'))
    if change=='truncated':a.write_text(a.read_text()+'{"time":')
    with pytest.raises(ValueError):measure_closed_loop(a,b,policy)


def test_measurements_reject_reversed_pump_control(tmp_path):
    a,b,policy=fixtures(tmp_path)
    b.write_text(b.read_text().replace('0.9','-0.9'))
    with pytest.raises(ValueError,match='polarity'):measure_closed_loop(a,b,policy)
