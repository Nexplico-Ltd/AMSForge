# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import json

import pytest

from amsforge.frontend.analyzer import analyze_text
from amsforge.ir import build_event_ir
from amsforge.runtime import execute_event_ir
from amsforge.runtime.event_values import EventExecutionError


def build(source):
    return build_event_ir(analyze_text(source, "always.vams"))


def records(run):
    return [json.loads(line) for line in run.assignments_ndjson.splitlines()]


def test_always_restarts_immediately_and_stops_before_events_after_boundary():
    run = execute_event_ir(build(
        "module m; integer x; always begin #2 x=1; #3 x=2; end endmodule"
    ), until_tick=10)

    assert [(record["tick"], record["value"]) for record in records(run)] == [
        (2, 1), (5, 2), (7, 1), (10, 2),
    ]
    assert [json.loads(line)["tick"] for line in run.events_ndjson.splitlines()] == [
        0, 2, 5, 7, 10,
    ]
    assert json.loads(run.state_json)["tick"] == 10


def test_boundary_dispatches_nonblocking_update_scheduled_at_boundary():
    run = execute_event_ir(build(
        "module m; integer x; always begin #2 #0 x<=1; end endmodule"
    ), until_tick=2)

    assert [(record["tick"], record["value"]) for record in records(run)] == [(2, 1)]
    assert json.loads(run.state_json)["declarations"][0]["value"] == 1
    events = [json.loads(line) for line in run.events_ndjson.splitlines()]
    assert [(event["tick"], event["delta"], event["phase"]) for event in events] == [
        (0, 0, "active"), (2, 0, "active"),
        (2, 1, "active"), (2, 1, "nonblocking-update"),
    ]


def test_zero_delay_before_positive_delay_preserves_delta_dispatch():
    run = execute_event_ir(build(
        "module m; integer x,y; always begin #0 #2 x=1; end "
        "initial begin #2 y=2; end endmodule"
    ), until_tick=2)

    events = [json.loads(line) for line in run.events_ndjson.splitlines()]
    assert [(event["tick"], event["delta"]) for event in events[:3]] == [
        (0, 0), (0, 0), (0, 1),
    ]
    assert [(record["tick"], record["target"]) for record in records(run)] == [
        (2, "y"), (2, "x"),
    ]


def test_initial_and_always_start_in_source_order():
    run = execute_event_ir(build(
        "module m; integer x,y; always begin x=1; #1 x=2; end "
        "initial y=3; endmodule"
    ), until_tick=1)

    assert [(record["tick"], record["target"], record["value"])
            for record in records(run)] == [
        (0, "x", 1), (0, "y", 3), (1, "x", 2), (1, "x", 1),
    ]


def test_initial_process_without_boundary_still_drains():
    run = execute_event_ir(build("module m; integer x; initial #4 x=7; endmodule"))

    assert [(record["tick"], record["value"]) for record in records(run)] == [(4, 7)]
    assert json.loads(run.state_json)["tick"] == 4


def test_always_process_requires_boundary_before_dispatch():
    with pytest.raises(EventExecutionError, match="always processes require until_tick"):
        execute_event_ir(build("module m; integer x; always #1 x=1; endmodule"))


@pytest.mark.parametrize("until_tick", [-1, True, 1.0])
def test_invalid_boundary_is_rejected_before_scheduler_mutation(monkeypatch, until_tick):
    from amsforge.runtime import event_executor

    scheduled = []
    original_schedule = event_executor.EventScheduler.schedule

    def track_schedule(scheduler, *args, **kwargs):
        scheduled.append(args)
        return original_schedule(scheduler, *args, **kwargs)

    monkeypatch.setattr(event_executor.EventScheduler, "schedule", track_schedule)
    with pytest.raises(EventExecutionError, match="until_tick must be a nonnegative integer"):
        execute_event_ir(
            build("module m; integer x; initial x=1; endmodule"),
            until_tick=until_tick,
        )

    assert scheduled == []


def test_state_tick_is_last_dispatched_tick_not_requested_boundary():
    run = execute_event_ir(build("module m; integer x; initial #2 x=9; endmodule"), until_tick=5)

    assert json.loads(run.state_json)["tick"] == 2
    assert [(record["tick"], record["value"]) for record in records(run)] == [(2, 9)]
