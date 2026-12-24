# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import json
from pathlib import Path

import pytest

from amsforge.elaboration import elaborate_project
from amsforge.project import load_project
from amsforge.ir.build_project import build_project_ir
from amsforge.ir import IRBuildError


def build(tmp_path, source, config=None, *, analysis_only=False):
    (tmp_path / "source.vams").write_text(source)
    p = tmp_path / "project.json"
    p.write_text(json.dumps(dict(schema_version="1.0", top="top", sources=["source.vams"])))
    return build_project_ir(elaborate_project(load_project(p)), config, _analysis_only=analysis_only)


def test_specialized_instances_keep_values_and_origins(tmp_path):
    source = """module child; parameter integer k=1; integer x;
    initial x=k; endmodule
    module top; child #(.k(2)) a(); child #(.k(3)) b(); endmodule"""
    ir = build(tmp_path, source)
    assert ir.schema_version == "1.10"
    parameters = {d.name: d.initializer.literal_value for d in ir.declarations if d.kind == "parameter"}
    assert [parameters[p.statements[0].value.symbol] for p in ir.event_processes] == [2, 3]
    origins = {o.id: o for o in ir.origins}
    for process, path in zip(ir.event_processes, [("top", "a"), ("top", "b")]):
        assert origins[process.origin_id].instance_path == path
        assert process.span.path == str(tmp_path / "source.vams")


@pytest.mark.parametrize("body", [
    'integer x; initial x=1.5;',
    'integer x; initial x=$random();',
    'electrical p; analog begin V(p)<+ddt(V(p)); end',
    'integer x; electrical p; initial x=V(p);',
    'integer x; electrical p; analog begin V(p)<+x; end',
])
def test_project_ir_does_not_bypass_supported_subset(tmp_path, body):
    with pytest.raises(IRBuildError):
        build(tmp_path, f'module top; {body} endmodule')


def test_project_event_output_port_survives_parent_metadata(tmp_path):
    ir = build(tmp_path, 'module top(o); output integer o; initial o=1; endmodule')
    assert ir.declarations[0].port_direction.value == 'output'
    assert ir.ports == (ir.declarations[0].name,)


def test_connected_child_initializer_keeps_its_source_origin(tmp_path):
    (tmp_path / 'top.vams').write_text('module top; integer seen; child u(.o(seen)); endmodule')
    (tmp_path / 'child.vams').write_text('module child(o); output integer o=0; always #1 o=1-o; endmodule')
    manifest = tmp_path / 'project.json'
    manifest.write_text(json.dumps(dict(schema_version='1.0', top='top', sources=['top.vams', 'child.vams'])))
    ir = build_project_ir(elaborate_project(load_project(manifest)))
    initializer = ir.declarations[0].initializer
    assert initializer.literal_value == 0
    origin = next(o for o in ir.origins if o.id == initializer.origin_id)
    assert origin.instance_path == ('top', 'u')
    assert origin.declaration_span.path == str(tmp_path / 'child.vams')
    assert initializer.span.path == str(tmp_path / 'child.vams')


@pytest.mark.parametrize('operator',['&&','||'])
def test_analog_if_accepts_combined_comparison_conditions(tmp_path,operator):
    ir=build(tmp_path,f'''module top(p); inout p; electrical p;
    analog begin if (V(p)>1.0 {operator} V(p)<0.0) I(p)<+1.0; else I(p)<+0.0; end endmodule''')
    assert ir.analog_processes[0].statements[0].condition.operator==operator


def test_cdr_vco_integral_keeps_source_and_origin(tmp_path):
    source = '''module top(control, clock_voltage);
      input control; output clock_voltage;
      electrical control, clock_voltage;
      parameter real f0=995000000.0, kvco=100000000.0;
      real phase;
      analog begin
        phase=idtmod(f0+kvco*V(control),0.6,1.0);
        V(clock_voltage)<+0.9+0.9*(phase<0.5 ? 1.0 : -1.0);
      end
    endmodule'''
    ir = build(tmp_path, source)
    assert ir.schema_version == '1.11'
    assignment = ir.analog_processes[0].statements[0]
    assert assignment.value.kind == 'idtmod'
    assert [x.literal_value for x in assignment.value.operands[1:]] == [0.6, 1.0]
    assert source[assignment.value.span.start.offset:assignment.value.span.end.offset].startswith('idtmod(')
    assert assignment.value.origin_id
    from amsforge.ir import render_ir_json, parse_ir_json
    encoded = render_ir_json(ir)
    assert render_ir_json(parse_ir_json(encoded)) == encoded


@pytest.mark.parametrize('call', [
    'idtmod(f0)', 'idtmod(f0,0.6,0.0)', 'idtmod(f0,0.6,-1.0)',
    'idtmod(f0,V(control),1.0)', 'idtmod(f0,0.6,V(control))',
    'idtmod(idtmod(f0,0.6,1.0),0.6,1.0)',
])
def test_cdr_vco_integral_rejects_other_forms_at_call(tmp_path, call):
    source = f'''module top(control); input control; electrical control;
      parameter real f0=995000000.0; real phase;
      analog begin phase={call}; end endmodule'''
    with pytest.raises(IRBuildError) as error:
        build(tmp_path, source)
    assert error.value.diagnostic.span.start.offset == source.index(call)


def test_cdr_schema_cannot_be_downgraded(tmp_path):
    from dataclasses import replace
    from amsforge.ir import validate_ir, IRValidationError
    ir = build(tmp_path, 'module top; real phase; analog begin phase=idtmod(1.0,0.6,1.0); end endmodule')
    with pytest.raises(IRValidationError, match='schema 1.11'):
        validate_ir(replace(ir, schema_version='1.10'))


def test_cdr_analog_local_cannot_have_event_writer(tmp_path):
    with pytest.raises(IRBuildError, match='multiple process writers'):
        build(tmp_path, 'module top; real phase; initial phase=0.0; analog begin phase=idtmod(1.0,0.6,1.0); end endmodule', analysis_only=True)


def test_cdr_ir_rejects_nested_integral(tmp_path):
    from dataclasses import replace
    from amsforge.ir import validate_ir, IRValidationError
    ir = build(tmp_path, 'module top; real phase; analog begin phase=idtmod(1.0,0.6,1.0); end endmodule')
    process = ir.analog_processes[0]
    assignment = process.statements[0]
    integral = assignment.value
    # Allocate new IDs while preserving valid source origins for the forged tree.
    inner = replace(integral, id='nested', operands=tuple(
        replace(v, id='nested_' + v.id) for v in integral.operands))
    value = replace(integral, operands=(inner, *integral.operands[1:]))
    forged = replace(ir, analog_processes=(replace(process, statements=(replace(assignment, value=value),)),))
    with pytest.raises(IRValidationError, match='nested idtmod'):
        validate_ir(forged)


@pytest.mark.parametrize('call', ['idtmod(1.0,1e999,1.0)', 'idtmod(1.0,0.6,1e999)'])
def test_cdr_nonfinite_integral_constants_fail(tmp_path, call):
    with pytest.raises(IRBuildError):
        build(tmp_path, f'module top; real phase; analog begin phase={call}; end endmodule')


def test_cdr_event_domain_integral_fails_at_call(tmp_path):
    source = 'module top; real phase; initial phase=idtmod(1.0,0.6,1.0); endmodule'
    with pytest.raises(IRBuildError) as error:
        build(tmp_path, source)
    assert error.value.diagnostic.span.start.offset == source.index('idtmod(')


def test_cdr_projection_keeps_analog_local_out_of_event_state(tmp_path):
    from amsforge.ir.extended_validate import domain_views
    ir = build(tmp_path, '''module top; real phase; integer bit_value=0;
      initial bit_value=1;
      analog begin phase=idtmod(1.0,0.6,1.0); end endmodule''', analysis_only=True)
    analog, event = domain_views(ir)
    phase = ir.analog_processes[0].statements[0].target.symbol
    assert phase in {d.name for d in analog.declarations}
    assert phase not in {d.name for d in event.declarations}


def test_cdr_schema_retains_required_filter_derivative(tmp_path):
    ir = build(tmp_path, '''module top(control, clock_voltage);
      inout control; output clock_voltage; electrical control, clock_voltage;
      real phase;
      analog begin
        I(control)<+V(control)/100000.0+1e-12*ddt(V(control));
        phase=idtmod(995000000.0+100000000.0*V(control),0.6,1.0);
        V(clock_voltage)<+phase;
      end endmodule''')
    from amsforge.backends.ngspice import lower_ngspice, render_veriloga
    rendered = render_veriloga(lower_ngspice(ir))
    assert 'ddt(' in rendered and 'idt(' in rendered and 'floor(' in rendered
    assert 'idtmod(' not in rendered


@pytest.mark.parametrize('assignment', ['phase<=1.0;', 'phase=#1 1.0;', 'phase[0]=1.0;'])
def test_cdr_rejects_unsupported_analog_assignment(tmp_path, assignment):
    with pytest.raises(IRBuildError):
        build(tmp_path, f'module top; real phase; analog begin {assignment} end endmodule')


def test_cdr_mixed_partition_reuses_legacy_event_executor(tmp_path):
    from tests.bridges.test_config import configuration
    from amsforge.bridges.config import parse_bridge_config
    from amsforge.ir.partition import partition_mixed_ir
    from amsforge.runtime.event_session import EventSession
    data = configuration()
    data['module'] = 'top'
    config = parse_bridge_config(json.dumps(data), 'bridges.json')
    ir = build(tmp_path, '''module top(out); output out; electrical out;
      real phase; integer sense; integer reacted=0;
      analog begin phase=idtmod(1.0,0.6,1.0); V(out)<+phase; end
      always @(posedge sense) reacted=1; endmodule''', config)
    parts = partition_mixed_ir(ir)
    assert parts.analog.schema_version == '1.11'
    assert parts.event.schema_version == '1.11'
    phase = ir.analog_processes[0].statements[0].target.symbol
    assert phase not in {d.name for d in parts.event.declarations}
    EventSession(parts.event)


def test_cdr_complementary_edges_share_immediate_flag(tmp_path):
    ir = build(tmp_path, '''module top; integer clock=0; integer flag=0;
      always @(negedge clock) flag=1;
      always @(posedge clock) begin flag=0; #100; end endmodule''')
    assert ir.schema_version == '1.11'


@pytest.mark.parametrize('second', [
    'always @(negedge clock) flag=0;',
    'always @(posedge other_clock) flag=0;',
    'always @(posedge clock) begin #1; flag=0; end',
    'always @(posedge clock) flag<=0;',
    'always @(posedge clock) begin flag=0; clock=0; end',
])
def test_cdr_shared_writer_rejects_unproven_ownership(tmp_path, second):
    with pytest.raises(IRBuildError, match='multiple'):
        build(tmp_path, f'''module top; integer clock=0, other_clock=0, flag=0;
          always @(negedge clock) flag=1; {second} endmodule''')


def test_frozen_cdr_project_compiles_deterministically():
    from pathlib import Path
    from amsforge.ir import render_ir_json
    path = Path(__file__).resolve().parents[2] / 'benchmarks/cdr/project.json'
    def compile_source():
        return build_project_ir(elaborate_project(load_project(path)), _analysis_only=True)
    first, second = compile_source(), compile_source()
    assert first.schema_version == '1.11'
    from amsforge.ir.extended_codec import extended_to_data
    assert json.dumps(extended_to_data(first),sort_keys=True) == json.dumps(extended_to_data(second),sort_keys=True)


def test_cdr_shared_flag_executes_both_edges_and_delayed_work(tmp_path):
    from amsforge.runtime.event_session import EventSession
    ir = build(tmp_path, '''module top; integer clock=0, flag=0, seen=0;
      initial begin #1 clock=1; #1 clock=0; #1 clock=1; end
      always @(negedge clock) flag=1;
      always @(posedge clock) begin seen=flag; flag=0; #1; end endmodule''')
    session = EventSession(ir)
    symbols = {o.original_symbol: d.name for d in ir.declarations
               for o in ir.origins if o.id == d.origin_id}
    session.run_through(1)
    assert session.state[symbols['flag']] == 0
    session.run_through(2)
    assert session.state[symbols['flag']] == 1
    session.run_through(3)
    assert session.state[symbols['seen']] == 1
    assert session.state[symbols['flag']] == 0


def test_frozen_prbs_event_sequence_matches_independent_reference(tmp_path):
    from pathlib import Path
    from amsforge.runtime.event_session import EventSession
    source = (Path(__file__).resolve().parents[2] / 'benchmarks/cdr/source/prbs.vams').read_text()
    ir = build(tmp_path, source.replace('module prbs(', 'module top('))
    session = EventSession(ir)
    symbol = ir.ports[0]
    state = 1
    for bit in range(127):
        session.run_through(bit * 1000000)
        assert session.state[symbol] == state & 1
        state = (state >> 1) | (((state ^ (state >> 1)) & 1) << 6)
    assert state == 1


@pytest.mark.parametrize('shift', [-1, 32])
def test_cdr_shift_count_fails_at_runtime(tmp_path, shift):
    from amsforge.runtime.event_session import EventSession
    from amsforge.runtime.event_values import EventExecutionError
    ir = build(tmp_path, f'module top; integer x; initial x=1 << ({shift}); endmodule')
    with pytest.raises(EventExecutionError, match='shift count'):
        EventSession(ir).run_through(0)


@pytest.mark.parametrize('value',['ddt(V(p))','idtmod(ddt(V(p)),0.6,1.0)'])
def test_cdr_analog_state_does_not_bypass_derivative_contract(tmp_path,value):
    with pytest.raises(IRBuildError,match='ddt requires an unconditional current contribution'):
        build(tmp_path,f'module top(p); inout p; electrical p; real phase; analog begin phase={value}; end endmodule')
