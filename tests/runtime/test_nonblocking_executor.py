# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Execution and scheduling contracts for nonblocking event assignments."""

import json

import pytest

from amsforge.frontend.analyzer import analyze_text
from amsforge.ir import build_event_ir
from amsforge.runtime import execute_event_ir
from amsforge.runtime.event_values import EventExecutionError
from amsforge.runtime.scheduler import EventScheduler


def run(source, limit=10_000):
    return execute_event_ir(
        build_event_ir(analyze_text(source, "nba.vams")),
        max_events_per_tick=limit,
    )


def assignments(result):
    return [json.loads(line) for line in result.assignments_ndjson.splitlines()]


def events(result):
    return [json.loads(line) for line in result.events_ndjson.splitlines()]


def state(result):
    return {
        item["name"]: item["value"]
        for item in json.loads(result.state_json)["declarations"]
    }


def test_nba_captures_rhs_before_later_blocking_write():
    result = run(
        "module m; integer x, y; initial begin "
        "x=0; y=1; x<=y; y=2; end endmodule"
    )
    assert state(result) == {"x": 1, "y": 2}
    assert [(item["target"], item["value"]) for item in assignments(result)] == [
        ("x", 0), ("y", 1), ("y", 2), ("x", 1)
    ]


def test_blocking_read_before_nba_commit_sees_old_value():
    result = run(
        "module m; integer x, y; initial begin "
        "x=0; x<=1; y=x; end endmodule"
    )
    assert state(result) == {"x": 1, "y": 0}
    assert [(item["target"], item["value"]) for item in assignments(result)] == [
        ("x", 0), ("y", 0), ("x", 1)
    ]


def test_multiple_nbas_commit_in_scheduler_order():
    result = run("module m; integer x; initial begin x<=1; x<=2; end endmodule")
    assert [(item["value"], item["delta"]) for item in assignments(result)] == [
        (1, 0), (2, 0)
    ]
    assert [item["phase"] for item in events(result)] == [
        "active", "nonblocking-update", "nonblocking-update"
    ]


def test_zero_delay_resume_sees_nba_commit_at_previous_delta():
    result = run(
        "module m; integer x, y; initial begin "
        "x=0; x<=1; #0 y=x; end endmodule"
    )
    assert state(result) == {"x": 1, "y": 1}
    assert [(item["target"], item["delta"], item["value"]) for item in assignments(result)] == [
        ("x", 0, 0), ("x", 0, 1), ("y", 1, 1)
    ]


def test_delayed_nba_commits_at_delayed_tick_after_process_ends():
    result = run("module m; integer x; initial #3 x<=1; endmodule")
    assert state(result) == {"x": 1}
    assert [(item["tick"], item["delta"], item["value"]) for item in assignments(result)] == [
        (3, 0, 1)
    ]
    assert events(result)[-1]["phase"] == "nonblocking-update"


def test_nba_only_process_commits_after_active_process_ends():
    result = run("module m; integer x; initial x<=1; endmodule")
    assert state(result) == {"x": 1}
    assert assignments(result)[0]["process_id"] == "p0"
    assert events(result)[-1]["event_id"] == assignments(result)[0]["statement_id"]


def test_dispatch_limit_at_pending_nba_reports_its_statement_span():
    source = "module m; integer x; initial x<=1; endmodule"
    with pytest.raises(EventExecutionError, match="dispatch limit exceeded") as caught:
        run(source, limit=1)
    assert caught.value.span.path == "nba.vams"
    assert source[caught.value.span.start.offset:caught.value.span.end.offset] == "x<=1"


def test_peek_next_event_does_not_change_queue_or_trace():
    scheduler = EventScheduler()
    assert scheduler.peek_next_event() is None
    first = scheduler.schedule("first", 2)
    second = scheduler.schedule("second", 3)
    before_trace = scheduler.trace_bytes()
    assert scheduler.peek_next_event() == first
    assert scheduler.peek_next_event() == first
    assert scheduler.trace_bytes() == before_trace
    assert scheduler.pop_next() == first
    assert scheduler.peek_next_event() == second
    assert scheduler.pop_next() == second
    assert scheduler.peek_next_event() is None
