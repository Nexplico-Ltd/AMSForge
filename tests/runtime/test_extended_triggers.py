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


def test_trigger_lists_coalesce_queued_inputs(tmp_path):
    ir = build(tmp_path, '''module top; integer a=0,b=0,n=0;
      initial begin a=1; b=1; end
      always @(a or b) n=n+1; endmodule''')
    assert state(execute_event_ir(ir, until_tick=0))[variable(ir,'n')] == 1


def test_changes_while_running_activate_following_delta(tmp_path):
    ir = build(tmp_path, '''module top; integer a=0,n=0;
      initial begin a=1; #1 a=0; end
      always @(a) begin n=n+1; #2 n=n+1; end endmodule''')
    run = execute_event_ir(ir,until_tick=4)
    assert [(r['tick'],r['delta'],r['value']) for r in records(run,variable(ir,'n'))] == [(0,0,1),(2,0,2),(2,1,3),(4,0,4)]


def test_nba_trigger_runs_after_updates_in_next_delta(tmp_path):
    ir = build(tmp_path, '''module top; integer a=0,b=0,n=0;
      initial begin a<=1; b<=1; end
      always @(posedge a or posedge b) n=n+1; endmodule''')
    run=execute_event_ir(ir, until_tick=0)
    assert [(r['tick'],r['delta'],r['value']) for r in records(run,variable(ir,'n'))] == [(0,1,1)]


def test_self_change_is_bounded(tmp_path):
    ir = build(tmp_path, "module top; integer a=0,b=0; initial b=1; always @(a or b) a=1-a; endmodule")
    with pytest.raises(EventExecutionError,match='dispatch limit'):
        execute_event_ir(ir, max_events_per_tick=5, until_tick=0)


def test_input_active_precedes_timed_nba_reset(tmp_path):
    ir=build(tmp_path, '''module top; integer input_clk=0,reset=0,seen=0;
      initial begin reset <= #(3) 1; end
      initial #3 input_clk=1;
      always @(input_clk or reset) begin if (input_clk && !reset) seen=1; end endmodule''')
    run=execute_event_ir(ir,until_tick=3)
    assert [(r['tick'],r['delta'],r['value']) for r in records(run,variable(ir,'seen'))] == [(3,0,1)]


def test_loaded_trigger_list_rejects_unknown_terms(tmp_path):
    ir=build(tmp_path,'module top; integer a=0,x=0; always @(a) x=a; endmodule')
    data=json.loads(render_ir_json(ir))
    data['event_processes'][0]['triggers'][0]['edge']='any'
    with pytest.raises(IRValidationError):
        parse_ir_json(json.dumps(data))


def test_physical_external_input_precedes_pending_reset(tmp_path):
    ir=build(tmp_path, '''module top; integer input_clk,reset=0,seen=0;
      initial reset <= #(3) 1;
      always @(input_clk or reset) if (input_clk && !reset) seen=1; endmodule''')
    symbol=variable(ir,'input_clk')
    session=EventSession.for_cosimulation(ir,CosimConfig(Fraction(1),Fraction(3)),(symbol,))
    session.initialize_external(symbol,0,bridge_id='input')
    session.drain_at(Fraction(0))
    session.commit_external(symbol,1,time=Fraction(3),bridge_id='input')
    session.drain_at(Fraction(3))
    assert session.state[variable(ir,'seen')]==1
    writes=[r for r in session.records if r['target']==variable(ir,'seen')]
    assert len(writes)==1 and writes[0]['delta']==0


def test_project_top_output_initializer_establishes_edge_baseline(tmp_path):
    ir=build(tmp_path,'module top(o); output integer o=0; always #1 o=1-o; endmodule')
    name=variable(ir,'o')
    run=execute_event_ir(ir,until_tick=2)
    assert [(r['tick'],r['value']) for r in records(run,name)]==[(1,1),(2,0)]
