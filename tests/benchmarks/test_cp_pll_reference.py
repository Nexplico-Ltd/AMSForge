# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from fractions import Fraction
from pathlib import Path
import ast
import pytest
from benchmarks.cp_pll.reference.loop import simulate_reference,rk4_step,nodal_derivative


def test_signed_nodal_equations_and_current_driven_capacitor():
    assert nodal_derivative(0.,0.,1e-4)==pytest.approx((2e7,0.))
    assert nodal_derivative(1.,0.,0.)==pytest.approx((-7.998e6,160000.))
    state=rk4_step((0.,0.,0.),1e-12,1e-4,False)
    assert state[0]==pytest.approx(2e-5,rel=1e-5)
    assert state[1]>0


def test_reference_uses_independent_equations_and_converges():
    runs=[simulate_reference(horizon_seconds=Fraction(1,1000000),step_seconds=Fraction(n,10**12),continuous_vco=False) for n in (20,10)]
    assert len(runs[0].edges)>10000
    assert max(abs(a.control-b.control) for a,b in zip(runs[0].voltages,runs[1].voltages))<1e-5
    for name in ('loop.py','pfd.py','divider.py','vco.py'):
        tree=ast.parse((Path(__file__).parents[2]/'benchmarks/cp_pll/reference'/name).read_text())
        for node in ast.walk(tree):
            if isinstance(node,(ast.Import,ast.ImportFrom)):
                assert 'amsforge' not in ast.unparse(node)


def test_continuous_reference_locates_half_cycle_to_sub_fs():
    run=simulate_reference(horizon_seconds=Fraction(1,10**9),step_seconds=Fraction(20,10**12),continuous_vco=True)
    ticks=[e.quarter_fs for e in run.edges if e.signal=='vco']
    assert ticks[0]/4==pytest.approx(.5/9.955e9*1e15,abs=.5)
    assert all(b>a for a,b in zip(ticks,ticks[1:]))


@pytest.mark.parametrize('horizon,step',[(0,1),(-1,1),(1,0),(1,-1)])
def test_reference_rejects_invalid_time(horizon,step):
    with pytest.raises(ValueError):simulate_reference(horizon_seconds=Fraction(horizon),step_seconds=Fraction(step),continuous_vco=False)


def test_rk4_matches_constant_current_two_state_closed_form():
    import math
    # Spectral solution of the independently written affine nodal matrix.
    a,b,c,d=2000.-8e6,8e6,160000.,-160000.
    trace=a+d;det=a*d-b*c
    low=(trace-math.sqrt(trace*trace-4*det))/2
    high=det/low
    u=2e7;end=250e-9
    slow=math.expm1(high*end)/high;fast=math.expm1(low*end)/low
    expected=((a-low)*u/(high-low)*slow+(high-a)*u/(high-low)*fast,
              c*u/(high-low)*(slow-fast))
    state=(0.,0.,0.)
    for _ in range(25000):state=rk4_step(state,10e-12,1e-4,False)
    assert state[:2]==pytest.approx(expected,abs=1e-11,rel=1e-11)


def test_adaptation_discrepancy_reports_terminal_edge_count():
    from benchmarks.cp_pll.reference.loop import ReferenceRun,Edge,Voltage
    from benchmarks.cp_pll.reference.generate import compare
    a=ReferenceRun(Fraction(1),Fraction(1),False,(Edge(1,'div',1),), (Voltage(0,0.,0.),))
    b=ReferenceRun(Fraction(1),Fraction(1),True,(Edge(1,'div',1),Edge(4,'div',0)), (Voltage(0,0.,0.),))
    with pytest.raises(ValueError,match='edge count'):compare(a,b,dict(locked=False),dict(locked=False))
    discrepancy=compare(a,b,dict(locked=False),dict(locked=False),allow_terminal_difference=True)
    assert discrepancy['unmatched_divided_edges']==dict(first=0,second=1)


def test_frozen_reference_sources_data_and_uncertainty_are_verified():
    import hashlib,json
    root=Path(__file__).parents[2]/'benchmarks/cp_pll'
    provenance=json.loads((root/'reference/provenance.json').read_text())
    policy=json.loads((root/'closed_loop_policy.json').read_text())
    assert provenance['generated_before_dut_closed_loop'] is True
    assert hashlib.sha256((root/'reference/provenance.json').read_bytes()).hexdigest()==policy['reference_provenance']['sha256']
    for name,digest in provenance['source_hashes'].items():
        path=root/name if name=='closed_loop_measure.py' else root/'reference'/name
        assert hashlib.sha256(path.read_bytes()).hexdigest()==digest
    for name,digest in provenance['data_hashes'].items():assert hashlib.sha256((root/name).read_bytes()).hexdigest()==digest
    assert hashlib.sha256((root/'reference/convergence.json').read_bytes()).hexdigest()==provenance['convergence_sha256']
    uncertainty=provenance['uncertainty_envelope'];budgets=policy['loop']['correlation']
    assert budgets['control_volts']['absolute']>=10*uncertainty['control_volts']
    for name in ('mean_frequency_ppm','divided_edge_seconds','activity_seconds','acquisition_seconds'):
        assert budgets[name]>=10*uncertainty[name]
    golden=json.loads((root/'reference/golden/nominal.json').read_text())
    assert golden['measurements']['locked'] and golden['measurements']['acquisition_seconds']==16e-6
    assert golden['source_hashes']==provenance['source_hashes']
