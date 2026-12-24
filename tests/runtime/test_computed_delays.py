# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from fractions import Fraction
import json
from dataclasses import replace

import pytest

from amsforge.runtime.event_executor import execute_event_ir
from amsforge.runtime.event_session import EventSession
from amsforge.runtime.event_timing import evaluate_delay
from amsforge.runtime.event_values import EventExecutionError
from amsforge.runtime.physical_time import CosimConfig
from amsforge.ir import parse_ir_json, render_ir_json, IRBuildError, IRValidationError
from tests.ir.test_project_ir import build


def variable(ir, original):
    origins={o.id:o for o in ir.origins}
    return next(d.name for d in ir.declarations if origins[d.origin_id].original_symbol==original)


def state(run):
    return {d['name']:d['value'] for d in json.loads(run.state_json)['declarations']}


def test_division_types_and_checked_ceil(tmp_path):
    ir=build(tmp_path, 'module top; integer a,b,c; real r; initial begin a=-7/2; b=7/-2; c=$ceil(3.1); r=7/2.0; end endmodule')
    result=state(execute_event_ir(parse_ir_json(render_ir_json(ir))))
    assert [result[variable(ir,n)] for n in ('a','b','c','r')]==[-3,-3,4,3.5]


def test_vco_nominal_half_period_is_50000_ticks(tmp_path):
    ir=build(tmp_path,'module top; real f; integer half; initial begin f=1e10; half=$ceil(0.5/f/1e-15); end endmodule')
    assert state(execute_event_ir(ir))[variable(ir,'half')]==50000


def test_computed_delay_is_captured_at_control(tmp_path):
    ir=build(tmp_path,'module top; integer n,x; initial #(n+2) x=1; endmodule')
    name=variable(ir,'n')
    session=EventSession.for_cosimulation(ir,CosimConfig(Fraction(1),Fraction(5)),(name,))
    session.initialize_external(name,1,bridge_id='input')
    session.drain_at(Fraction(0))
    assert session.next_time()==3
    session.commit_external(name,0,time=Fraction(1),bridge_id='input')
    session.drain_at(Fraction(1))
    assert session.next_time()==3
    session.drain_at(Fraction(3))
    assert session.state[variable(ir,'x')]==1


def test_zero_computed_delay_resumes_next_delta(tmp_path):
    ir=build(tmp_path,'module top; integer n,x; initial begin n=0; #n x=1; end endmodule')
    run=execute_event_ir(ir)
    assignment=[json.loads(line) for line in run.assignments_ndjson.splitlines() if json.loads(line)['target']==variable(ir,'x')][0]
    assert assignment['tick']==0
    assert assignment['delta']==1


@pytest.mark.parametrize('body,message', [
    ('integer x; initial x=1/0;', 'division by zero'),
    ('integer x; initial x=$ceil(2147483648.0);', '32-bit'),
    ('real x; initial x=1e308/1e-308;', 'finite'),
    ('integer n,x; initial #n x=1;', 'uninitialized'),
    ('integer x; initial #(-1) x=1;', 'nonnegative'),
    ('integer x; always begin x=1; #(x-1) x=2; end', 'positive time'),
])
def test_computed_runtime_failures_are_source_located(tmp_path,body,message):
    ir=build(tmp_path,f'module top; {body} endmodule')
    with pytest.raises(EventExecutionError,match=message) as error:
        execute_event_ir(ir,until_tick=5)
    assert error.value.span.path==str(tmp_path/'source.vams')


def test_real_computed_delay_rejected_before_execution(tmp_path):
    with pytest.raises(IRBuildError):
        build(tmp_path,'module top; integer x; initial #(1.5) x=1; endmodule')


def test_forged_delay_type_and_ceiling_arity_are_rejected(tmp_path):
    ir=build(tmp_path,'module top; integer n,x; initial begin n=1; #n x=$ceil(2.0); end endmodule')
    data=json.loads(render_ir_json(ir))
    data['event_processes'][0]['statements'][1]['ticks_expr']['value_type']='real'
    with pytest.raises(IRValidationError):
        parse_ir_json(json.dumps(data))
    data=json.loads(render_ir_json(ir))
    data['event_processes'][0]['statements'][2]['value']['operands']=[]
    with pytest.raises(IRValidationError):
        parse_ir_json(json.dumps(data))


def test_extended_division_inside_negated_condition(tmp_path):
    ir = build(tmp_path, "module top; integer x; initial if (!(1/2)) x=1; else x=0; endmodule")
    assert state(execute_event_ir(ir))[variable(ir, "x")] == 1
