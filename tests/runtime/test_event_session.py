# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.

import json

import pytest
from fractions import Fraction

from amsforge.frontend.analyzer import analyze_text
from amsforge.ir import build_event_ir
from amsforge.runtime import execute_event_ir
from amsforge.runtime.event_session import EventSession
from amsforge.runtime.event_values import EventExecutionError
from amsforge.runtime.physical_time import CosimConfig


def build(source):
    return build_event_ir(analyze_text(source, "session.vams"))


def test_pause_resume_matches_one_shot():
    module = build(
        "module m; integer clk, q; "
        "initial begin clk=0; #1 clk=1; #2 clk=0; end "
        "always @(posedge clk) begin q=1; #1 q<=2; end endmodule"
    )
    session = EventSession(module)
    session.run_through(1)
    session.run_through(4)

    assert session.snapshot() == execute_event_ir(module, until_tick=4)


def test_snapshot_does_not_dispatch():
    module = build("module m; integer x; initial begin #2 x=7; #2 x=9; end endmodule")
    session = EventSession(module)
    session.run_through(1)
    before = session.snapshot()
    assert session.snapshot() == before
    assert session.next_time() == 2
    session.run_through(3)
    assert session.snapshot() != before


def test_failed_session_cannot_resume():
    session = EventSession(build("module m; integer x,y; initial y=x; endmodule"))
    with pytest.raises(EventExecutionError, match="uninitialized value x"):
        session.run_through(0)
    before = session.snapshot().events_ndjson
    with pytest.raises(EventExecutionError, match="terminal"):
        session.run_through(1)
    assert session.snapshot().events_ndjson == before
    assert len(before.splitlines()) == 1


def test_fractional_edge_delay_origin():
    module = build(
        "module m; integer clk,q,z; initial z=0; "
        "always @(posedge clk) begin q=1; #1 q=2; end endmodule"
    )
    config = CosimConfig(Fraction(1, 1_000_000_000), Fraction(5, 1_000_000_000))
    session = EventSession.for_cosimulation(module, config, ("clk",))
    session.initialize_external("clk", 0, bridge_id="clock")
    session.drain_at(Fraction(0))
    crossing = Fraction(17, 5_000_000_000)
    session.drain_at(crossing)
    session.commit_external("clk", 1, time=crossing, bridge_id="clock")
    session.drain_at(crossing)
    assert session.next_time() == Fraction(22, 5_000_000_000)
    session.drain_at(Fraction(22, 5_000_000_000))
    assert session.state["q"] == 2


def test_external_inputs_require_schema_17_and_no_source_writer():
    module = build("module m; integer clk,q,r; initial begin clk=0; q=0; end "
                   "always @(posedge clk) r=1; endmodule")
    config = CosimConfig(Fraction(1), Fraction(4))
    with pytest.raises(EventExecutionError, match="source-process writer"):
        EventSession.for_cosimulation(module, config, ("clk",))


def test_tolerance_uses_effective_delay_origin():
    module = build(
        "module m; integer clk,q,z; initial begin #5 z=1; #2 z=2; end "
        "always @(posedge clk) q=1; endmodule"
    )
    config = CosimConfig(
        Fraction(1), Fraction(10), event_time_tolerance_seconds=Fraction(1),
    )
    session = EventSession.for_cosimulation(module, config, ("clk",))
    session.initialize_external("clk", 0, bridge_id="clock")
    session.drain_at(Fraction(0))
    session.drain_at(Fraction(4))
    session.commit_external("clk", 1, time=Fraction(4), bridge_id="clock")
    session.drain_at(Fraction(4))

    assert session.state["z"] == 1
    assert session.next_time() == Fraction(6)


def test_tolerance_group_keeps_same_boundary_nba_after_active_events():
    module = build(
        "module m; integer clk,x,y,z; initial begin #5 x<=1; end "
        "initial begin #5 y=1; end always @(posedge clk) z=2; endmodule"
    )
    config = CosimConfig(
        Fraction(1), Fraction(5), event_time_tolerance_seconds=Fraction(1),
    )
    session = EventSession.for_cosimulation(module, config, ("clk",))
    session.drain_at(Fraction(0))
    session.drain_at(Fraction(4))

    at_boundary = [event for event in session.scheduler.trace()
                   if event.nominal_time == Fraction(5)]
    assert [event.phase for event in at_boundary] == ["active", "active", "nonblocking-update"]


def test_nba_edge_activation_inherits_nominal_bucket_after_later_nba():
    module = build(
        "module m; integer clk,x,y; "
        "initial begin clk=0; #5 clk<=1; end "
        "initial begin x=0; #5 x<=1; end "
        "always @(posedge clk) y=1; endmodule"
    )
    config = CosimConfig(
        Fraction(1), Fraction(5), event_time_tolerance_seconds=Fraction(1),
    )
    session = EventSession.for_cosimulation(module, config, ())
    session.drain_at(Fraction(0))
    session.drain_at(Fraction(4))

    at_boundary = [event for event in session.scheduler.trace()
                   if event.nominal_time == Fraction(5)]
    assert [(event.phase, event.delta) for event in at_boundary] == [
        ("active", 0), ("active", 0),
        ("nonblocking-update", 0), ("nonblocking-update", 0),
        ("active", 1),
    ]
