# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import json

import pytest

from amsforge.frontend.analyzer import analyze_text
from amsforge.ir import build_event_ir
from amsforge.runtime import execute_event_ir
from amsforge.runtime.event_values import EventExecutionError


def run(source, limit=10_000):
    module = build_event_ir(analyze_text(source, "delay.vams"))
    return execute_event_ir(module, max_events_per_tick=limit)


def records(result):
    return [json.loads(line) for line in result.assignments_ndjson.splitlines()]


def test_positive_and_zero_delay_resume_at_correct_tick_and_delta():
    result = run("module m; integer x; initial begin #3 x = 1; #0 x = 2; end endmodule")
    assert [(item["tick"], item["delta"], item["value"]) for item in records(result)] == [
        (3, 0, 1), (3, 1, 2)
    ]
    assert json.loads(result.state_json)["tick"] == 3


def test_zero_delay_waits_for_other_process_at_delta_zero():
    result = run("module m; integer x, y; initial #0 x = 1; initial y = 2; endmodule")
    assert [(item["target"], item["delta"]) for item in records(result)] == [
        ("y", 0), ("x", 1)
    ]


def test_nested_delay_block_accumulates_ticks():
    result = run("module m; integer x; initial #2 begin x = 1; #3 x = 2; end endmodule")
    assert [(item["tick"], item["value"]) for item in records(result)] == [(2, 1), (5, 2)]


def test_repeated_zero_delay_hits_dispatch_limit_with_source_span():
    source = "module m; integer x; initial #0 #0 #0 x = 1; endmodule"
    with pytest.raises(EventExecutionError, match="dispatch limit exceeded") as caught:
        run(source, limit=2)
    assert caught.value.span.path == "delay.vams"
    assert source[caught.value.span.start.offset] == "#"
