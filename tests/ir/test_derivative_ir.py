# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from dataclasses import replace
import json
import pytest
from amsforge.frontend.analyzer import analyze_text
from amsforge.ir import build_analog_ir, validate_ir, IRValidationError
from amsforge.ir.build import IRBuildError
from amsforge.ir.codec import parse_ir_json, render_ir_json
from amsforge.backends.ngspice import lower_ngspice, render_veriloga


def source(value, *, target='I(p,n)', body=None, params='parameter real c=1e-12; parameter real k=2;'):
    return f'module m(p,n); inout p,n; electrical p,n; {params} analog begin {body or target+"<+"+value+";"} end endmodule'


@pytest.mark.parametrize('value', ['ddt(V(p))','c*ddt(V(p,n))','ddt(V(p,n))*c','-ddt(V(p,n))/k',
    'I(p,n)+c*ddt(V(p,n))','(c+k)*ddt(V(p,n))','ddt(V(p))-ddt(V(n))'])
def test_derivative_roundtrip_and_backend(value):
    text=source(value)
    analysis=analyze_text(text,'derivative.vams')
    assert not analysis.diagnostics
    ir=build_analog_ir(analysis)
    assert ir.schema_version=='1.9'
    assert parse_ir_json(render_ir_json(ir))==ir
    assert 'ddt(V(af_d' in render_veriloga(lower_ngspice(ir))
    derivative=next(x for x in analysis.semantic_ast.expressions if x.kind=='call:ddt')
    assert text[derivative.span.start.offset:derivative.span.end.offset].startswith('ddt(V(')


@pytest.mark.parametrize('value', ['ddt(I(p))','ddt(1)','ddt()','ddt(V(p),1)','ddt(ddt(V(p)))',
    'V(p)*ddt(V(p))','ddt(V(p))*ddt(V(n))','1/ddt(V(p))','ddt(V(p))/0',
    'transition(ddt(V(p)),0,1)','ddt(V(p))**2','V(p)>0 ? ddt(V(p)) : 0','ddt(V(c))'])
def test_illegal_derivative_values_have_analysis_diagnostics(value):
    analysis=analyze_text(source(value),'invalid-ddt.vams')
    assert analysis.diagnostics
    with pytest.raises(IRBuildError):build_analog_ir(analysis)


@pytest.mark.parametrize('body', ['if (V(p)>0) I(p)<+ddt(V(p));','if (ddt(V(p))>0) I(p)<+1;',
    'V(p)<+ddt(V(p));','I(p)<+1; I(n)<+ddt(V(n));'])
def test_derivative_contexts(body):
    analysis=analyze_text(source('0',body=body),'context.vams')
    if body.startswith('I(p)'):
        assert not analysis.diagnostics
    else:assert analysis.diagnostics


@pytest.mark.parametrize('params', ['parameter real c=k; parameter real k=c;',
    'parameter real c=1e308*1e308;', 'parameter real c=1/0;', 'parameter real c=unknown;'])
def test_derivative_coefficients_reject_invalid_constants(params):
    analysis=analyze_text(source('c*ddt(V(p))',params=params),'constant.vams')
    assert analysis.diagnostics


def test_forward_parameter_coefficient_is_valid():
    assert not analyze_text(source('c*ddt(V(p))',params='parameter real c=k; parameter real k=1e-12;'),'forward.vams').diagnostics


def test_ddt_parameter_initializer_and_event_use_are_rejected():
    for text in [source('1',params='parameter real c=ddt(V(p));'),
                 'module m; real c; initial begin c=ddt(1); end endmodule']:
        assert analyze_text(text,'context.vams').diagnostics


@pytest.mark.parametrize('version',['1.0','1.1','1.2','1.3','1.4','1.5','1.6','1.7','1.8'])
def test_old_versions_cannot_admit_ddt(version):
    ir=build_analog_ir(analyze_text(source('ddt(V(p))'),'old.vams'))
    with pytest.raises(IRValidationError):validate_ir(replace(ir,schema_version=version))


@pytest.mark.parametrize('change', ['arity','type','payload','context','dynamic','direction'])
def test_loaded_ir_enforces_derivative_contract(change):
    ir=build_analog_ir(analyze_text(source('c*ddt(V(p))'),'mutated.vams'))
    data=json.loads(render_ir_json(ir))
    stmt=data['analog_processes'][0]['statements'][0]; derivative=stmt['value']['operands'][1]
    if change=='arity':derivative['operands']=[]
    elif change=='type':derivative['value_type']='integer'
    elif change=='payload':derivative['operator']='+'
    elif change=='context':stmt['target']['kind']='probe_v'
    elif change=='dynamic':stmt['value']['operands'][0]=derivative['operands'][0]
    elif change=='direction':data['declarations'][0]['port_direction']=None
    with pytest.raises((IRValidationError,ValueError)):parse_ir_json(json.dumps(data))


def test_input_target_still_rejected_and_ordinary_schema_unchanged():
    text=source('ddt(V(p))').replace('inout p,n;','input p; output n;')
    with pytest.raises(IRBuildError):build_analog_ir(analyze_text(text,'input.vams'))
    assert build_analog_ir(analyze_text(source('1'),'plain.vams')).schema_version=='1.1'


def test_derivative_ir_cannot_carry_events_or_bridges():
    from tests.ir.test_mixed_ir import build
    mixed=build()
    derivative=build_analog_ir(analyze_text(source('ddt(V(p))'),'pure.vams'))
    for bad in [replace(derivative,event_processes=mixed.event_processes),
                replace(derivative,bridges=mixed.bridges)]:
        with pytest.raises(IRValidationError):validate_ir(bad)


def test_mixed_derivatives_rejected_before_and_after_projection():
    from tests.ir.test_mixed_ir import SOURCE,build
    with pytest.raises(IRBuildError):build(SOURCE.replace('conductance * V(out)','conductance * ddt(V(out))'))
    mixed=build()
    statement=mixed.analog_processes[0].statements[0]
    value=statement.value
    derivative=replace(value,id='derivative_extra',kind='ddt',operands=(value.operands[1],),operator=None)
    bad_statement=replace(statement,value=derivative)
    bad_process=replace(mixed.analog_processes[0],statements=(bad_statement,))
    with pytest.raises(IRValidationError):validate_ir(replace(mixed,analog_processes=(bad_process,)))


def test_derivative_compile_failure_is_atomic(tmp_path):
    from amsforge.cli import main
    path=tmp_path/'invalid.vams';path.write_text(source('V(p)*ddt(V(p))'))
    ir=tmp_path/'model.json';ir.write_text('preserve')
    assert main(['compile',str(path),'--emit-ir',str(ir)])!=0
    assert ir.read_text()=='preserve'
    output=tmp_path/'build'
    assert main(['compile',str(path),'--backend','ngspice','--output-dir',str(output)])!=0
    assert not output.exists()


def test_derivative_coefficient_uses_existing_constant_conditionals():
    text=source('c*ddt(V(p))',params='parameter real c=k>0 ? 1e-12 : 2e-12; parameter integer k=1;')
    result=analyze_text(text,'conditional-constant.vams')
    assert not result.diagnostics
    assert build_analog_ir(result).schema_version=='1.9'


@pytest.mark.parametrize('initializer', ['1/2', '-1/2', '1/-2', '-3 % 2 + 1', '3 % -2 - 1'])
def test_integer_derivative_denominators_use_truncating_arithmetic(initializer):
    text=source('ddt(V(p))/c',params=f'parameter integer c={initializer};')
    assert any('denominator must be nonzero' in d.message for d in analyze_text(text,'integer-coefficient.vams').diagnostics)


@pytest.mark.parametrize('initializer', ['1/2', '-1/2', '1/-2', '-3 % 2 + 1', '3 % -2 - 1'])
def test_loaded_ir_rejects_integer_zero_derivative_denominator(initializer):
    text=source('ddt(V(p))/c',params=f'parameter integer c={initializer};')
    # Build the parameter expression independently of derivative validation.
    plain=build_analog_ir(analyze_text(text.replace('ddt(V(p))/c','1'),'integer-coefficient.vams'))
    valid=build_analog_ir(analyze_text(source('ddt(V(p))/c',params='parameter integer c=1;'),'valid.vams'))
    data=json.loads(render_ir_json(valid))
    initializer_data=next(d for d in json.loads(render_ir_json(plain))['declarations'] if d['name']=='c')['initializer']
    def rename(node):
        node['id']='coefficient_'+node['id']
        for child in node['operands']: rename(child)
    rename(initializer_data)
    next(d for d in data['declarations'] if d['name']=='c')['initializer']=initializer_data
    with pytest.raises(IRValidationError,match='denominator must be nonzero'):
        parse_ir_json(json.dumps(data))


@pytest.mark.parametrize('params,denominator', [
    ('parameter real c=1;','c/2'),
    ('parameter integer c=1;','c/2.0'),
    ('parameter integer c=1;','(c>0 ? 1 : 1.0)/2'),
])
def test_real_derivative_denominators_preserve_numeric_promotion(params,denominator):
    analysis=analyze_text(source(f'ddt(V(p))/({denominator})',params=params),'real-coefficient.vams')
    assert not analysis.diagnostics
    assert parse_ir_json(render_ir_json(build_analog_ir(analysis))).schema_version=='1.9'
