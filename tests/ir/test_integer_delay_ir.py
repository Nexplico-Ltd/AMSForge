# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import json

import pytest

from amsforge.frontend.analyzer import analyze_text
from amsforge.ir import build_event_ir
from amsforge.ir.codec import parse_ir_json, render_ir_json
from amsforge.ir.validate import IRValidationError


def delayed_module():
    source = "module m; integer x; initial begin #0 x = 1; #3 x = x + 1; end endmodule"
    return source, build_event_ir(analyze_text(source, "delay.vams"))


def test_delay_ir_round_trip_and_source_order():
    source, module = delayed_module()
    assert module.schema_version == "1.3"
    statements = module.event_processes[0].statements
    assert [type(item).__name__ for item in statements] == [
        "IRDelay", "IRBlockingAssignment", "IRDelay", "IRBlockingAssignment"
    ]
    assert [item.ticks for item in statements if type(item).__name__ == "IRDelay"] == [0, 3]
    assert source[statements[0].span.start.offset] == "#"
    assert source[statements[2].span.start.offset] == "#"
    assert parse_ir_json(render_ir_json(module)) == module


@pytest.mark.parametrize("bad", [True, 1.5, -1, "3"])
def test_delay_ir_rejects_invalid_ticks(bad):
    _, module = delayed_module()
    data = json.loads(render_ir_json(module))
    data["event_processes"][0]["statements"][0]["ticks"] = bad
    with pytest.raises(IRValidationError):
        parse_ir_json(json.dumps(data))


@pytest.mark.parametrize("mutation", [
    lambda data: data.pop("span"),
    lambda data: data.update(extra=1),
    lambda data: data.update(kind="nonblocking_assignment"),
])
def test_delay_ir_requires_exact_fields(mutation):
    _, module = delayed_module()
    data = json.loads(render_ir_json(module))
    mutation(data["event_processes"][0]["statements"][0])
    with pytest.raises(IRValidationError):
        parse_ir_json(json.dumps(data))


def test_delay_id_must_be_unique():
    _, module = delayed_module()
    data = json.loads(render_ir_json(module))
    data["event_processes"][0]["statements"][0]["id"] = data["event_processes"][0]["id"]
    with pytest.raises(IRValidationError, match="duplicate node id"):
        parse_ir_json(json.dumps(data))


def test_delayed_cross_process_conflict_uses_later_reference():
    source = (
        "module m; integer x, y; initial #2 x = 1; "
        "initial #3 y = x; endmodule"
    )
    from amsforge.ir import IRBuildError

    with pytest.raises(IRBuildError, match="process-order conflict") as caught:
        build_event_ir(analyze_text(source, "conflict.vams"))
    assert source[caught.value.diagnostic.span.start.offset] == "x"
    assert caught.value.diagnostic.span.start.offset == source.rindex("x")
