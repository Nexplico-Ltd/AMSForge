# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Runtime dispatch semantics for edge-triggered event processes."""

import json

import pytest

from amsforge.frontend.analyzer import analyze_text
from amsforge.ir import build_event_ir
from amsforge.runtime import execute_event_ir
from amsforge.runtime.event_values import EventExecutionError


def build(source):
    return build_event_ir(analyze_text(source, "edge.vams"))


def events(run):
    return [json.loads(line) for line in run.events_ndjson.splitlines()]


def assignments(run):
    return [json.loads(line) for line in run.assignments_ndjson.splitlines()]


def test_edge_waits_for_second_binary_write():
    module = build(
        "module m; integer clk, pos, pos2, neg; "
        "initial begin clk=1; #1 clk=0; clk=0; #1 clk=1; end "
        "always @(posedge clk) pos=clk; "
        "always @(posedge clk) pos2=clk; "
        "always @(negedge clk) neg=clk; endmodule"
    )
    run = execute_event_ir(module, until_tick=2)
    edge_processes = [process.id for process in module.event_processes if process.trigger]

    assert [(item["tick"], item["delta"], item["phase"], item["event_id"])
            for item in events(run)] == [
        (0, 0, "active", module.event_processes[0].id),
        (1, 0, "active", module.event_processes[0].id),
        (1, 0, "active", edge_processes[2]),
        (2, 0, "active", module.event_processes[0].id),
        (2, 0, "active", edge_processes[0]),
        (2, 0, "active", edge_processes[1]),
    ]
    assert [(item["tick"], item["target"], item["value"])
            for item in assignments(run)] == [
        (0, "clk", 1), (1, "clk", 0), (1, "clk", 0),
        (1, "neg", 0), (2, "clk", 1), (2, "pos", 1), (2, "pos2", 1),
    ]


def test_nba_trigger_moves_to_next_delta():
    module = build(
        "module m; integer clk, sampled; "
        "initial begin clk=0; clk<=1; end "
        "always @(posedge clk) sampled=clk; endmodule"
    )
    run = execute_event_ir(module, until_tick=0)
    edge_process = next(process for process in module.event_processes if process.trigger)

    assert [(item["tick"], item["delta"], item["phase"], item["event_id"])
            for item in events(run)] == [
        (0, 0, "active", module.event_processes[0].id),
        (0, 0, "nonblocking-update", module.event_processes[0].statements[1].id),
        (0, 1, "active", edge_process.id),
    ]
    assert [(item["tick"], item["target"], item["value"])
            for item in assignments(run)] == [
        (0, "clk", 0), (0, "clk", 1), (0, "sampled", 1),
    ]


def test_edge_activations_coalesce_while_queued():
    module = build(
        "module m; integer clk, sampled; "
        "initial begin clk=0; clk=1; clk=0; clk=1; end "
        "always @(posedge clk) sampled=clk; endmodule"
    )
    run = execute_event_ir(module, until_tick=0)
    edge_process = next(process for process in module.event_processes if process.trigger)

    assert [(item["tick"], item["delta"], item["phase"], item["event_id"])
            for item in events(run)] == [
        (0, 0, "active", module.event_processes[0].id),
        (0, 0, "active", edge_process.id),
    ]
    assert [(item["tick"], item["target"], item["value"])
            for item in assignments(run)] == [
        (0, "clk", 0), (0, "clk", 1), (0, "clk", 0),
        (0, "clk", 1), (0, "sampled", 1),
    ]


def test_busy_edge_process_ignores_new_edges():
    module = build(
        "module m; integer clk, hits; "
        "initial begin clk=0; #1 clk=1; #1 clk=0; clk=1; #1 clk=0; #2 clk=1; end "
        "always @(posedge clk) begin hits=1; #2 hits=2; end endmodule"
    )
    run = execute_event_ir(module, until_tick=6)
    edge_process = next(process for process in module.event_processes if process.trigger)
    edge_dispatches = [item for item in events(run) if item["event_id"] == edge_process.id]

    assert [(item["tick"], item["delta"], item["phase"], item["event_id"])
            for item in edge_dispatches] == [
        (1, 0, "active", edge_process.id),
        (3, 0, "active", edge_process.id),
        (5, 0, "active", edge_process.id),
    ]
    assert [(item["tick"], item["target"], item["value"])
            for item in assignments(run) if item["target"] == "hits"] == [
            (1, "hits", 1), (3, "hits", 2), (5, "hits", 1),
    ]


def test_edge_process_reads_current_state_and_continues_through_branch_and_delay():
    module = build(
        "module m; integer clk, data, out; "
        "initial begin clk=0; #1 clk=1; end "
        "initial begin data=4; #1 data=9; end "
        "always @(posedge clk) begin if (clk) out=data; #1 out=10; end "
        "endmodule"
    )
    run = execute_event_ir(module, until_tick=2)

    assert [(item["tick"], item["target"], item["value"])
            for item in assignments(run)] == [
        (0, "clk", 0), (0, "data", 4), (1, "clk", 1),
        (1, "data", 9), (1, "out", 9), (2, "out", 10),
    ]


def test_uninitialized_edge_process_read_keeps_expression_source_span():
    source = (
        "module m; integer clk, data, out; "
        "initial begin clk=0; #1 clk=1; end "
        "always @(posedge clk) out=data; endmodule"
    )
    with pytest.raises(EventExecutionError, match="uninitialized value data") as caught:
        execute_event_ir(build(source), until_tick=1)

    assert source[caught.value.span.start.offset:caught.value.span.end.offset] == "data"


def test_nonbinary_watched_write_fails_at_assignment_span():
    source = "module m; integer clk, sink; initial clk=2; always @(posedge clk) sink=1; endmodule"
    with pytest.raises(EventExecutionError, match="binary 0 or 1") as caught:
        execute_event_ir(build(source), until_tick=0)

    assert source[caught.value.span.start.offset:caught.value.span.end.offset] == "clk=2"


def test_edge_process_obeys_inclusive_boundary():
    module = build(
        "module m; integer clk, hits; "
        "initial begin clk=0; #2 clk=1; end "
        "always @(posedge clk) hits=1; endmodule"
    )
    run = execute_event_ir(module, until_tick=2)
    edge_process = next(process for process in module.event_processes if process.trigger)

    assert events(run)[-1]["event_id"] == edge_process.id
    assert json.loads(run.state_json)["tick"] == 2
    assert [(item["tick"], item["target"], item["value"])
            for item in assignments(run) if item["target"] == "hits"] == [(2, "hits", 1)]


def test_edge_dispatch_limit_reports_next_statement_span():
    source = (
        "module m; integer clk, sink; "
        "initial begin clk=0; clk=1; end "
        "always @(posedge clk) begin #0 sink=1; end endmodule"
    )
    with pytest.raises(EventExecutionError, match="dispatch limit exceeded") as caught:
        execute_event_ir(build(source), max_events_per_tick=2, until_tick=0)

    assert source[caught.value.span.start.offset:caught.value.span.end.offset] == "sink=1"
