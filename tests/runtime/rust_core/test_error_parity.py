# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Error message and span parity between the Python reference and the native core."""
import pytest
from amsforge.frontend.analyzer import analyze_text
from amsforge.ir import build_event_ir
from amsforge.runtime.event_session import EventSession
from amsforge.runtime.event_values import EventExecutionError
from .reference import capture_native
pytestmark=pytest.mark.rust_native


def build(source):
    return build_event_ir(analyze_text(source,'parity.vams'))


def project(tmp_path,text):
    from tests.integration.test_project_cli import fixture
    from amsforge.project import load_project
    from amsforge.project_commands import compile_project
    return compile_project(load_project(fixture(tmp_path,text)),None)


def python_error(module,horizon=0,**kw):
    try:
        session=EventSession(module,event_sink=[],assignment_sink=[],**kw)
        session.run_through(horizon)
    except EventExecutionError as e:return (str(e),e.span)
    return None


def native_error(module,horizon=0,**kw):
    from amsforge.runtime.rust_core.adapter import RustEventSession
    try:
        session=RustEventSession(module,event_sink=[],assignment_sink=[],**kw)
        session.run_through(horizon)
    except EventExecutionError as e:return (str(e),e.span)
    return None


def assert_parity(module,horizon=0,**kw):
    expected=python_error(module,horizon,**kw)
    assert expected is not None
    assert native_error(module,horizon,**kw)==expected


def test_pending_error_span_uses_process_span_in_schema_12():
    module=build('module m; integer x,y; initial x=1; initial y=1; endmodule')
    assert module.schema_version=='1.2'
    assert_parity(module,max_events_per_tick=1)


def test_pending_error_span_uses_statement_span_in_schema_13_to_17():
    module=build('module m; integer x,y,u,v; initial begin x=1; #1 y=1; end initial begin u=2; #1 v=2; end endmodule')
    assert module.schema_version=='1.3'
    assert_parity(module,1,max_events_per_tick=1)


def test_duplicate_case_labels_are_reported_depth_first(tmp_path):
    module=build('module m; integer x,y; initial begin '
                 'if (1) case (2) 1: x=0; 1: x=1; endcase '
                 'case (3) 1: y=0; 1: y=1; endcase end endmodule')
    assert_parity(module)


def test_watched_variable_errors_follow_subscription_order(tmp_path):
    module=project(tmp_path,'module top; integer a=5; integer b=7; always @(posedge b) a=0; always @(posedge a) b=0; endmodule')
    assert module.schema_version=='1.10'
    assert_parity(module)
