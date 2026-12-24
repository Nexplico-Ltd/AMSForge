# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Circular-integral lowering preserves distinct analog state and origins."""
from dataclasses import FrozenInstanceError, replace
import json
import pytest
from amsforge.project import load_project
from amsforge.elaboration import elaborate_project
from amsforge.ir.build_project import build_project_ir
from amsforge.ir import render_ir_json
from amsforge.backends.ngspice.lower import BackendLoweringError, lower_ngspice, _lower_expr
from amsforge.backends.ngspice.render import render_veriloga
from amsforge.frontend.analyzer import analyze_text
from amsforge.ir import build_analog_ir


def build(tmp_path, source):
    (tmp_path/'source.vams').write_text(source)
    path=tmp_path/'project.json'
    path.write_text(json.dumps({'schema_version':'1.0','top':'top','sources':['source.vams']}))
    return build_project_ir(elaborate_project(load_project(path)))


@pytest.mark.parametrize('initial,modulus',[(0.6,1.0),(-0.4,2.0)])
def test_integral_has_one_native_state_and_modulo(tmp_path, initial, modulus):
    ir=build(tmp_path,f'module top; real phase; analog begin phase=idtmod(995000000.0,{initial},{modulus}); end endmodule')
    before=render_ir_json(ir); assignment=ir.analog_processes[0].statements[0]
    backend=lower_ngspice(ir); text=render_veriloga(backend)
    assert text.count('idt(')==1 and 'idtmod(' not in text
    assert text.count('floor(')==1
    helper=backend.integrals[0]
    assert helper.ir_expr_id==assignment.value.id
    assert helper.origin_id==assignment.origin_id
    assert helper.span==assignment.value.span
    assert backend.processes[0][0].origin_id==assignment.origin_id
    assert backend.processes[0][1].ir_id==assignment.id
    assert text.count(helper.helper_name)>=4
    assert render_ir_json(ir)==before and ir.schema_version=='1.11'
    assert lower_ngspice(ir)==backend
    with pytest.raises(FrozenInstanceError): helper.helper_name='changed'


def test_integral_helpers_are_stable_and_collision_free(tmp_path):
    ir=build(tmp_path,'module top; real __af_integral_0,phase; analog begin phase=idtmod(1.0,0.6,1.0); end endmodule')
    backend=lower_ngspice(ir)
    helper=backend.integrals[0].helper_name
    assert helper not in set(backend.names)|set(backend.names.values())
    assert len({d.name for d in backend.declarations})==len(backend.declarations)
    assert render_veriloga(backend)==render_veriloga(lower_ngspice(ir))


def test_two_integral_instances_keep_independent_states(tmp_path):
    ir=build(tmp_path,'''module osc; real phase; analog begin phase=idtmod(1.0,0.6,1.0); end endmodule
    module top; osc a(); osc b(); endmodule''')
    backend=lower_ngspice(ir)
    assert len(backend.integrals)==2
    assert len({v.helper_name for v in backend.integrals})==2
    assert len({v.ir_expr_id for v in backend.integrals})==2
    origins={o.id:o.instance_path for o in ir.origins}
    assert [origins[v.origin_id] for v in backend.integrals]==[('top','a'),('top','b')]
    assert render_veriloga(backend).count('idt(')==2


def test_conditional_integral_rejected_at_source_span(tmp_path):
    ir=build(tmp_path,'module top(p); input p; electrical p; real phase; analog begin if(V(p)>0.0) phase=idtmod(1.0,0.6,1.0); end endmodule')
    assignment=ir.analog_processes[0].statements[0].then_statements[0]
    with pytest.raises(BackendLoweringError,match='conditional') as error: lower_ngspice(ir)
    assert error.value.span==assignment.value.span


def test_models_without_integrals_are_unchanged():
    ir=build_analog_ir(analyze_text('module m; electrical p; analog begin V(p)<+1.0; end endmodule','m.vams'))
    backend=lower_ngspice(ir)
    assert backend.integrals==()
    assert render_veriloga(backend)=='`include "disciplines.vams"\nmodule af_model();\nelectrical af_d0;\nanalog begin\n  V(af_d0) <+ 1.0;\nend\nendmodule\n'


@pytest.mark.parametrize('kind',['idt','floor','abstime'])
def test_backend_only_functions_cannot_enter_from_ir(tmp_path,kind):
    ir=build(tmp_path,'module top; real phase; analog begin phase=idtmod(1.0,0.6,1.0); end endmodule')
    with pytest.raises(BackendLoweringError,match='unmapped expression'):
        _lower_expr(replace(ir.analog_processes[0].statements[0].value,kind=kind),{})
