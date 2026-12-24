# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import json

import pytest

from amsforge.frontend.analyzer import analyze_text
from amsforge.ir import build_event_ir
from amsforge.ir.codec import parse_ir_json, render_ir_json
from amsforge.ir.validate import IRValidationError


def test_nonblocking_ir_round_trip_preserves_order_ids_fields_and_spans():
    source = (
        "module m; integer x; initial begin "
        "x = 0; x <= x + 1; #2 x <= 3; end endmodule"
    )
    module = build_event_ir(analyze_text(source, "nba.vams"))

    assert module.schema_version == "1.4"
    statements = module.event_processes[0].statements
    assert [type(item).__name__ for item in statements] == [
        "IRBlockingAssignment",
        "IRNonblockingAssignment",
        "IRDelay",
        "IRNonblockingAssignment",
    ]
    assert [item.id for item in statements] == ["s0", "s1", "s2", "s3"]

    data = json.loads(render_ir_json(module))
    nonblocking = [item for item in data["event_processes"][0]["statements"]
                   if item["kind"] == "nonblocking_assignment"]
    assert len(nonblocking) == 2
    first = nonblocking[0]
    assert set(first) == {"kind", "id", "target", "value", "span"}
    assert first["id"] == "s1"
    assert first["target"]["symbol"] == "x"
    assert first["value"]["kind"] == "binary"
    assert source[first["span"]["start"]["offset"]:first["span"]["end"]["offset"]] == "x <= x + 1"
    assert parse_ir_json(render_ir_json(module)) == module


def test_nonblocking_only_process_is_valid_schema_1_4():
    module = build_event_ir(analyze_text(
        "module m; integer x; initial x <= 1; endmodule", "nba_only.vams"
    ))

    assert module.schema_version == "1.4"
    assert len(module.event_processes[0].statements) == 1
    assert type(module.event_processes[0].statements[0]).__name__ == "IRNonblockingAssignment"


def test_event_ir_version_selection_keeps_legacy_schema_choices():
    blocking = build_event_ir(analyze_text(
        "module m; integer x; initial x = 1; endmodule", "blocking.vams"
    ))
    delayed = build_event_ir(analyze_text(
        "module m; integer x; initial #2 x = 1; endmodule", "delayed.vams"
    ))

    assert blocking.schema_version == "1.2"
    assert delayed.schema_version == "1.3"


@pytest.mark.parametrize("mutation", [
    "extra_field",
    "missing_value",
    "missing_span",
    "duplicate_id",
    "parameter_target",
    "schema_1_3",
])
def test_nonblocking_ir_rejects_malformed_or_wrong_version_nodes(mutation):
    source = (
        "module m; integer x; parameter integer P=2; "
        "initial x <= 1; endmodule"
    )
    module = build_event_ir(analyze_text(source, "nba.vams"))
    data = json.loads(render_ir_json(module))
    node = data["event_processes"][0]["statements"][0]

    if mutation == "extra_field":
        node["extra"] = True
    elif mutation == "missing_value":
        del node["value"]
    elif mutation == "missing_span":
        del node["span"]
    elif mutation == "duplicate_id":
        node["id"] = data["event_processes"][0]["id"]
    elif mutation == "parameter_target":
        node["target"]["symbol"] = "P"
    else:
        data["schema_version"] = "1.3"

    with pytest.raises(IRValidationError):
        parse_ir_json(json.dumps(data))


def test_nonblocking_cross_process_conflict_points_to_later_reference():
    source = (
        "module m; integer x; initial #2 x <= 1; "
        "initial #3 x <= x + 1; endmodule"
    )

    from amsforge.ir import IRBuildError

    with pytest.raises(IRBuildError, match="process-order conflict") as caught:
        build_event_ir(analyze_text(source, "nba_conflict.vams"))
    assert caught.value.diagnostic.span.start.offset == source.index("x <=", source.index("initial #3"))


@pytest.mark.parametrize("schema_version", ["1.2", "1.3", "1.4"])
@pytest.mark.parametrize("invalid_kind", [[], {}, 3])
def test_event_ir_rejects_nonstring_statement_kind_as_validation_error(
    schema_version, invalid_kind
):
    source = "module m; integer x; initial x <= 1; endmodule"
    module = build_event_ir(analyze_text(source, "bad_kind.vams"))
    data = json.loads(render_ir_json(module))
    data["schema_version"] = schema_version
    data["event_processes"][0]["statements"][0]["kind"] = invalid_kind

    with pytest.raises(IRValidationError):
        parse_ir_json(json.dumps(data))
