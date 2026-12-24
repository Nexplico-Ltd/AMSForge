# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import json

import pytest

from amsforge.frontend.analyzer import analyze_text
from amsforge.ir import build_event_ir
from amsforge.runtime import execute_event_ir
from amsforge.runtime.event_values import EventExecutionError


def test_zero_delay_resumes_nested_branch_then_parent():
    source = (
        "module m; integer x,y; initial begin x=0; "
        "if (1) begin x <= 1; #0 y=x; end x=2; end endmodule"
    )
    module = build_event_ir(analyze_text(source, "nested.vams"))
    run = execute_event_ir(module)
    state = json.loads(run.state_json)
    assert {item["name"]: item["value"] for item in state["declarations"]} == {"x": 2, "y": 1}
    records = [json.loads(line) for line in run.assignments_ndjson.splitlines()]
    assert [(item["target"], item["delta"], item["value"]) for item in records] == [
        ("x", 0, 0), ("x", 0, 1), ("y", 1, 1), ("x", 1, 2),
    ]


def test_case_default_first_is_fallback_and_only_selected_arm_assigns():
    source = (
        "module m; integer x,y; initial begin x=9; "
        "case (x) default: y=8; 1,2: y=7; endcase end endmodule"
    )
    run = execute_event_ir(build_event_ir(analyze_text(source, "default_first.vams")))
    state = json.loads(run.state_json)
    assert {item["name"]: item["value"] for item in state["declarations"]} == {"x": 9, "y": 8}
    records = [json.loads(line) for line in run.assignments_ndjson.splitlines()]
    assert [item["target"] for item in records] == ["x", "y"]


def test_unmatched_case_without_default_is_noop():
    source = "module m; integer x,y; initial begin x=5; case (x) 1: y=10; endcase end endmodule"
    run = execute_event_ir(build_event_ir(analyze_text(source, "no_match.vams")))
    state = {item["name"]: item for item in json.loads(run.state_json)["declarations"]}
    assert state["y"]["initialized"] is False
    assert [json.loads(line)["target"] for line in run.assignments_ndjson.splitlines()] == ["x"]


def test_positive_delay_inside_branch_resumes_parent_sequence():
    source = "module m; integer x; initial begin if (1) begin #2 x=1; end x=2; end endmodule"
    run = execute_event_ir(build_event_ir(analyze_text(source, "positive_nested.vams")))
    records = [json.loads(line) for line in run.assignments_ndjson.splitlines()]
    assert [(item["tick"], item["value"]) for item in records] == [(2, 1), (2, 2)]


def test_duplicate_parameter_labels_fail_before_dispatch_at_later_label():
    source = (
        "module m; parameter integer A=1, B=1; integer x; "
        "initial case (x) A: x=2; B: x=3; endcase endmodule"
    )
    module = build_event_ir(analyze_text(source, "duplicate_label.vams"))
    with pytest.raises(EventExecutionError, match="duplicate case label") as error:
        execute_event_ir(module)
    assert source[error.value.span.start.offset:error.value.span.end.offset] == "B"


def test_nested_dispatch_limit_reports_next_pending_statement():
    source = "module m; integer x; initial if (1) begin #0 #0 x=1; end endmodule"
    module = build_event_ir(analyze_text(source, "nested_limit.vams"))
    with pytest.raises(EventExecutionError, match="dispatch limit exceeded") as error:
        execute_event_ir(module, max_events_per_tick=1)
    assert source[error.value.span.start.offset:error.value.span.end.offset] == "#0"
    assert error.value.span.start.offset == source.index("#0", source.index("#0") + 1)


def test_case_parameter_identifier_prefixed_with_default_is_matched_normally():
    source = (
        "module m; parameter integer default_label=1; integer x,y; "
        "initial begin x=2; y=0; case (x) default_label: y=7; endcase end endmodule"
    )
    run = execute_event_ir(build_event_ir(analyze_text(source, "default_label.vams")))
    state = {item["name"]: item["value"] for item in json.loads(run.state_json)["declarations"]}
    assert state == {"default_label": 1, "x": 2, "y": 0}


@pytest.mark.parametrize(
    ("condition", "then_body", "else_body"),
    [("1", ";", "x=2;"), ("0", "x=2;", ";")],
)
def test_if_else_explicit_null_statement_is_a_noop(condition, then_body, else_body):
    source = (
        "module m; integer x; initial begin x=0; "
        f"if ({condition}) {then_body} else {else_body} end endmodule"
    )
    run = execute_event_ir(build_event_ir(analyze_text(source, "null_if.vams")))
    assert json.loads(run.state_json)["declarations"][0]["value"] == 0
