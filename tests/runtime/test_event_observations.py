# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from fractions import Fraction
import pytest
from amsforge.runtime.event_session import EventSession
from amsforge.runtime.physical_time import CosimConfig
from cosim_helpers import event_module
from tests.ir.test_project_ir import build


def test_observer_preserves_commit_order_and_existing_traces(tmp_path):
    module = build(tmp_path, 'module top; integer x; initial begin x=0; x<=1; #0 x=1; #1 x<= #(1) 0; end endmodule')
    baseline = EventSession(module)
    commits = []
    observed = EventSession(module, on_commit=commits.append)
    baseline.run_through(3)
    observed.run_through(3)
    assert observed.snapshot() == baseline.snapshot()
    assert [(c.value, c.time, c.delta, c.phase) for c in commits] == [
        (0, 0, 0, 'active'), (1, 0, 0, 'nonblocking-update'),
        (1, 0, 1, 'active'), (0, 2, 0, 'nonblocking-update')]
    assert [c.sequence for c in commits] == [0, 1, 2, 3]


def test_external_baseline_has_no_invented_phase():
    module = event_module('module m; integer clk,q,z; initial z=0; always @(posedge clk) q=1; endmodule')
    config = CosimConfig(Fraction(1), Fraction(3))
    commits = []
    observed = EventSession.for_cosimulation(module, config, ('clk',), on_commit=commits.append)
    baseline = EventSession.for_cosimulation(module, config, ('clk',))
    for session in (observed, baseline):
        session.initialize_external('clk', 0, bridge_id='sense')
        session.drain_at(Fraction(0))
        session.commit_external('clk', 1, time=Fraction(1), bridge_id='sense')
        session.drain_at(Fraction(1))
    assert observed.state == baseline.state
    assert observed.physical_trace_bytes() == baseline.physical_trace_bytes()
    assert commits[0].phase is None and commits[0].delta is None
    assert commits[0].bridge_id == 'sense'
    assert commits[-1].target == 'q' and commits[-1].value == 1


def test_observer_failure_makes_session_terminal():
    module = event_module('module m; integer x; initial x=1; endmodule')
    def fail(commit):
        raise OSError('recording failure')
    session = EventSession(module, on_commit=fail)
    with pytest.raises(OSError, match='recording failure'):
        session.run_through(0)
    assert session.terminal
