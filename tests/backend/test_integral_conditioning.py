# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Exact additive integral conditioning retains the source mathematical contract."""
import pytest
from amsforge.backends.ngspice.lower import lower_ngspice
from amsforge.backends.ngspice.render import render_veriloga
from amsforge.backends.ngspice.integral import integral_provenance
from amsforge.ir import render_ir_json
from tests.backend.test_cdr_integral_lowering import build


def evaluate(expr, time, values):
    if expr.kind=='literal':return expr.value
    if expr.kind=='reference':return values[expr.name]
    if expr.kind=='abstime':return time
    if expr.kind=='probe_v':return .05+1e5*time
    if expr.kind=='binary':
        a,b=(evaluate(e,time,values) for e in expr.operands)
        return {'+':lambda:a+b,'-':lambda:a-b,'*':lambda:a*b,'/':lambda:a/b}[expr.operator]()
    if expr.kind=='idt':
        frequency, initial=expr.operands
        # These probes have linear frequency, so trapezoid is the exact oracle.
        return evaluate(initial,0.,values)+.5*time*(evaluate(frequency,0.,values)+evaluate(frequency,time,values))
    raise AssertionError(expr.kind)


@pytest.mark.parametrize('frequency', ['f0+gain*V(control)', 'gain*V(control)+f0',
    '(f0*2.0)+gain*V(control)', '995000000.0+gain*V(control)'])
def test_additive_conditioning_is_exact_for_time_invariant_component(tmp_path, frequency):
    ir=build(tmp_path,f'''module top(control); input control; electrical control;
    parameter real f0=995000000.0,gain=100000000.0; real phase;
    analog begin phase=idtmod({frequency},0.6,1.0); end endmodule''')
    before=render_ir_json(ir);backend=lower_ngspice(ir);text=render_veriloga(backend)
    assert '$abstime' in text and text.count('idt(')==1 and text.count('floor(')==1
    values={d.name:d.initializer.value for d in backend.declarations if d.kind=='parameter'}
    assignment=backend.processes[0][0]
    slope=1990e6 if '2.0' in frequency else 995e6
    for time in (0.,1e-9,227e-9,2646e-9,4096e-9):
        expected=.6+slope*time+1e8*(.05*time+.5e5*time*time)
        assert evaluate(assignment.value,time,values)==pytest.approx(expected,rel=1e-15,abs=1e-13)
    assert render_ir_json(ir)==before
    state=backend.integrals[0]
    assert state.span==ir.analog_processes[0].statements[0].value.span
    record=integral_provenance(backend)
    assert record['analog_integral_strategy']=='constant-frequency-split-integral-modulo-v2'
    assert record['generated_integrals'][0]['constant_frequency_ir_expr_id']
    assert lower_ngspice(ir)==backend


@pytest.mark.parametrize('frequency', ['f0', 'gain*V(control)', 'V(control)+V(other)', 'x+V(control)'])
def test_unproven_or_fully_constant_integrand_preserves_existing_route(tmp_path, frequency):
    ir=build(tmp_path,f'''module top(control,other); input control,other; electrical control,other;
    parameter real f0=995000000.0,gain=100000000.0; real phase,x;
    analog begin x=V(other); phase=idtmod({frequency},0.6,1.0); end endmodule''')
    backend=lower_ngspice(ir)
    assert '$abstime' not in render_veriloga(backend)
    assert integral_provenance(backend)['analog_integral_strategy']=='zero-origin-integral-modulo-v1'
