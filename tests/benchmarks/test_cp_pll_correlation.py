# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from fractions import Fraction
import json
from pathlib import Path
import pytest
from tests.integration.cp_pll_closed_loop_checks import correlate
from tests.backend.run_cp_pll_closed_loop import run_bounded

ROOT=Path(__file__).parents[2]/'benchmarks/cp_pll'


def reference_files(tmp_path):
    golden=json.loads((ROOT/'reference/golden/nominal.json').read_text());unit=Fraction(**golden['time_unit_seconds'])
    def record(t):return dict(numerator=t.numerator,denominator=t.denominator)
    a=tmp_path/'edges.ndjson';b=tmp_path/'voltages.ndjson'
    a.write_text(''.join(json.dumps(dict(time=record(t*unit),signal=s,value=v))+'\n' for t,s,v in golden['edges']))
    b.write_text(''.join(json.dumps(dict(time=record(t*unit),control=v,auxiliary=w))+'\n' for t,v,w in golden['voltages']))
    return a,b,json.loads((ROOT/'closed_loop_policy.json').read_text())


def test_exact_reference_passes_correlation(tmp_path):
    assert correlate(*reference_files(tmp_path))['measurements']['locked']


@pytest.mark.parametrize('quantity',['control','edge'])
def test_locked_run_outside_reference_budget_fails(tmp_path,quantity):
    a,b,policy=reference_files(tmp_path)
    if quantity=='control':
        rows=list(map(json.loads,b.read_text().splitlines()))
        for r in rows:r['control']+=.003
        b.write_text(''.join(json.dumps(r)+'\n' for r in rows))
    else:
        rows=list(map(json.loads,a.read_text().splitlines()))
        for r in rows:
            if r['signal']=='div':
                t=Fraction(**r['time'])+Fraction(100,10**12)
                r['time']=dict(numerator=t.numerator,denominator=t.denominator)
        rows.sort(key=lambda r:Fraction(**r['time']))
        a.write_text(''.join(json.dumps(r)+'\n' for r in rows))
    with pytest.raises(ValueError,match='correlation'):correlate(a,b,policy)


def test_bounded_run_timeout_is_failed_and_process_stops(tmp_path):
    import sys
    result=run_bounded([sys.executable,'-c','import time; time.sleep(10)'],tmp_path,timeout=.05,rss_limit_bytes=512*1024**2)
    assert result['status']=='failed' and result['reason']=='wall timeout'
    assert result['returncode'] is not None
