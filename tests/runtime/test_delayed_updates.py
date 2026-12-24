# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import json
from fractions import Fraction
import pytest
from amsforge.ir import IRBuildError, IRValidationError, parse_ir_json, render_ir_json
from amsforge.runtime.event_executor import execute_event_ir
from amsforge.runtime.event_session import EventSession
from amsforge.runtime.event_values import EventExecutionError
from amsforge.runtime.physical_time import CosimConfig
from tests.ir.test_project_ir import build
from tests.runtime.test_computed_delays import variable, state


def records(run, name):
    return [r for r in map(json.loads, run.assignments_ndjson.splitlines()) if r['target'] == name]


def test_delayed_update_captures_without_suspending_process(tmp_path):
    ir = build(tmp_path, '''module top; integer rhs=1,x=0;
      initial begin x <= #(3) rhs; rhs=0; x <= #(4) rhs; rhs=9; end endmodule''')
    run = execute_event_ir(parse_ir_json(render_ir_json(ir)))
    assert [(r['tick'],r['value']) for r in records(run, variable(ir,'x'))] == [(3,1),(4,0)]
    assert state(run)[variable(ir,'rhs')] == 9


def test_transport_updates_from_repeated_statement_and_insertion_order(tmp_path):
    ir = build(tmp_path, '''module top; integer x=0,n=0;
      always begin #1 n=n+1; x <= #(3) n; x <= #(3) 0; end endmodule''')
    run = execute_event_ir(ir, until_tick=6)
    assert [(r['tick'],r['value']) for r in records(run,variable(ir,'x'))] == [(4,1),(4,0),(5,2),(5,0),(6,3),(6,0)]


def test_zero_delayed_update_is_nba_and_does_not_block(tmp_path):
    ir = build(tmp_path, 'module top; integer x=0,y=0; initial begin x <= #(0) 1; y=x; end endmodule')
    run = execute_event_ir(ir)
    assert state(run)[variable(ir,'y')] == 0
    assert records(run,variable(ir,'x'))[0]['tick'] == 0



@pytest.mark.parametrize('source',[
    'integer a=1,b=a; initial a=2;',
    'integer a=0; initial a=1; always @(a) a=0;',
    'real a=0.0; integer n=0; always @(a) n=n+1;',
    'integer a=0,n=0; always @(a or a) n=n+1;',
    'integer a=0; initial a = #(2) 1;',
    'integer a=0; initial a <= #(1.5) 1;',
])
def test_invalid_extended_event_constructs_fail_closed(tmp_path,source):
    with pytest.raises((IRBuildError,IRValidationError)):
        build(tmp_path,f'module top; {source} endmodule')


def test_constant_variable_initialization_and_single_writer(tmp_path):
    ir=build(tmp_path,'module top; parameter integer P=3; integer n=P; initial n=n+1; endmodule')
    assert state(execute_event_ir(ir))[variable(ir,'n')] == 4


def test_controller_accepts_input_while_outputs_are_pending(tmp_path):
    ir=build(tmp_path, '''module top; integer a=0,x=0;
      initial begin a=1; #1 a=0; end
      always @(a) x <= #(3) a; endmodule''')
    run=execute_event_ir(ir,until_tick=4)
    assert [(r['tick'],r['value']) for r in records(run,variable(ir,'x'))] == [(3,1),(4,0)]


def test_loaded_ir_rejects_noninteger_delayed_ticks(tmp_path):
    ir=build(tmp_path,'module top; integer x=0; initial x <= #(1) 1; endmodule')
    data=json.loads(render_ir_json(ir))
    data['event_processes'][0]['statements'][0]['ticks_expr']['value_type']='real'
    with pytest.raises(IRValidationError):
        parse_ir_json(json.dumps(data))


def test_bridge_owned_initializer_is_rejected(tmp_path):
    ir=build(tmp_path,'module top; integer a=0,x=0; always @(a) x=a; endmodule')
    with pytest.raises(EventExecutionError,match='initializer'):
        EventSession.for_cosimulation(ir,CosimConfig(Fraction(1),Fraction(2)),(variable(ir,'a'),))
