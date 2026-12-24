# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Project sensitivity lists coalesce, rearm, and preserve NBA delta ordering."""
import pytest
from .project_cases import project_module
from .reference import capture_native,capture_python
from .test_error_parity import assert_parity
from tests.runtime.test_computed_delays import variable
pytestmark=pytest.mark.rust_native


def test_both_edges_of_one_symbol_activate_once(tmp_path):
    module=project_module(tmp_path,'module top; integer a=0,n=0; initial begin #1 a=1; a=1; #1 a=0; end always @(posedge a or negedge a or a) n=n+1; endmodule')
    native,_=capture_native(module,(0,1,2))
    assert native==capture_python(module,(2,))
    assert native['state'][variable(module,'n')]==2


def test_multiple_inputs_coalesce_and_running_changes_reactivate(tmp_path):
    module=project_module(tmp_path,'module top; integer a=0,b=0,n=0; initial begin a=1; b=1; #1 a=0; b=0; end always @(a or b) begin n=n+1; #2 n=n+1; end endmodule')
    native,_=capture_native(module,(4,))
    assert native==capture_python(module,(4,))
    writes=[(r['tick'],r['delta'],r['value']) for r in native['assignments'] if r['target']==variable(module,'n')]
    assert writes==[(0,0,1),(2,0,2),(2,1,3),(4,0,4)]


def test_nba_trigger_lists_run_once_in_next_delta(tmp_path):
    module=project_module(tmp_path,'module top; integer a=0,b=0,n=0; initial begin a<=1; b<=1; end always @(posedge a or posedge b) n=n+1; endmodule')
    native,_=capture_native(module,(0,))
    assert native==capture_python(module,(0,))
    assert [(r['delta'],r['value']) for r in native['assignments'] if r['target']==variable(module,'n')]==[(1,1)]


@pytest.mark.parametrize('body',[
    'integer a=2,n=0; always @(a) n=n+1;',
    'integer a=0,n=0; initial a=2; always @(a) n=n+1;',
])
def test_watched_value_errors_match_reference(tmp_path,body):
    assert_parity(project_module(tmp_path,f'module top; {body} endmodule'))


def test_self_change_remains_bounded(tmp_path):
    from .test_error_parity import python_error,native_error
    module=project_module(tmp_path,'module top; integer a=0,b=0; initial b=1; always @(a or b) a=1-a; endmodule')
    expected=python_error(module,max_events_per_tick=5)
    assert expected is not None and 'dispatch limit' in expected[0]
    assert native_error(module,max_events_per_tick=5)==expected
