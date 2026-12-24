# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import json
from dataclasses import replace

import pytest

from amsforge.ir.codec import parse_ir_json, render_ir_json
from amsforge.ir.model import IRExpr, IRIf
from amsforge.frontend.semantic import ValueType
from amsforge.ir.validate import IRValidationError
from amsforge.frontend.syntax import PortDirection


def test_round_trip_is_canonical(sample_ir):
    first = render_ir_json(sample_ir)
    assert first == render_ir_json(sample_ir)
    assert first.endswith("\n")
    assert parse_ir_json(first) == sample_ir
    assert render_ir_json(parse_ir_json(first)) == first


def test_schema_11_requires_direction_field_and_round_trips_port_directions(sample_ir):
    data = json.loads(render_ir_json(sample_ir))
    data["schema_version"] = "1.1"
    data["declarations"][0]["kind"] = "port"
    data["declarations"][0]["port_direction"] = "output"
    data["ports"] = ["a"]

    parsed = parse_ir_json(json.dumps(data))
    assert parsed.schema_version == "1.1"
    assert parsed.declarations[0].port_direction is PortDirection.OUTPUT
    assert json.loads(render_ir_json(parsed))["declarations"][0]["port_direction"] == "output"
    assert json.loads(render_ir_json(parsed))["declarations"][0]["port_direction"] is not None


def test_schema_10_round_trip_keeps_exact_legacy_declaration_fields(sample_ir):
    legacy_data = json.loads(render_ir_json(sample_ir))
    legacy_data["declarations"][0]["kind"] = "port"
    legacy_data["ports"] = ["a"]
    rendered = json.dumps(legacy_data, separators=(",", ":")) + "\n"
    parsed = parse_ir_json(rendered)

    assert parsed.schema_version == "1.0"
    assert parsed.declarations[0].port_direction is None
    assert "port_direction" not in json.loads(render_ir_json(parsed))["declarations"][0]
    assert set(json.loads(rendered)["declarations"][0]) == {
        "id", "name", "kind", "value_type", "domain", "span", "initializer"
    }


def test_schema_11_renders_null_direction_for_non_port_declarations(sample_ir):
    data = json.loads(render_ir_json(sample_ir))
    data["schema_version"] = "1.1"
    data["declarations"][0]["port_direction"] = None

    parsed = parse_ir_json(json.dumps(data))

    assert parsed.declarations[0].port_direction is None
    assert json.loads(render_ir_json(parsed))["declarations"][0]["port_direction"] is None


@pytest.mark.parametrize("mutation", [
    lambda declaration: declaration.pop("port_direction"),
    lambda declaration: declaration.update(port_direction="input"),
    lambda declaration: declaration.update(kind="port", port_direction="sideways"),
])
def test_schema_11_rejects_missing_non_port_or_unknown_direction(sample_ir, mutation):
    data = json.loads(render_ir_json(sample_ir))
    data["schema_version"] = "1.1"
    data["declarations"][0]["port_direction"] = None
    mutation(data["declarations"][0])
    if data["declarations"][0]["kind"] == "port":
        data["ports"] = [data["declarations"][0]["name"]]

    with pytest.raises(IRValidationError):
        parse_ir_json(json.dumps(data))


@pytest.mark.parametrize(("path", "value"), [
    (("schema_version",), "2.0"),
    (("declarations", 0, "id"), "e0"),
    (("analog_processes", 0, "statements", 0, "target", "operands", 0, "symbol"), "missing"),
    (("analog_processes", 0, "statements", 0, "value", "value_type"), "real"),
    (("span",), None),
])
def test_corrupt_serialized_ir_is_rejected(sample_ir, path, value):
    data = json.loads(render_ir_json(sample_ir))
    node = data
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = value
    with pytest.raises(IRValidationError):
        parse_ir_json(json.dumps(data))


@pytest.mark.parametrize("change", [
    lambda d: d.update(extra=1),
    lambda d: d.pop("name"),
    lambda d: d["span"].update(start_line=1.5),
    lambda d: d["declarations"][0].update(domain="event"),
    lambda d: d["analog_processes"][0]["statements"][0]["value"].update(literal_value=float("nan")),
])
def test_schema_and_numeric_corruption_is_rejected(sample_ir, change):
    data = json.loads(render_ir_json(sample_ir))
    change(data)
    with pytest.raises(IRValidationError):
        parse_ir_json(json.dumps(data))


def test_duplicate_json_keys_are_rejected(sample_ir):
    text = render_ir_json(sample_ir)
    with pytest.raises(IRValidationError, match="duplicate JSON key"):
        parse_ir_json(text.replace('"schema_version":"1.0"',
                                   '"schema_version":"1.0","schema_version":"1.0"'))


def test_nested_if_round_trips_without_losing_statement_order(sample_ir):
    statement = sample_ir.analog_processes[0].statements[0]
    condition = IRExpr("e3", "literal", ValueType.INTEGER, sample_ir.span, literal_value=1)
    branch = IRIf("s1", condition, (statement,), (), sample_ir.span)
    process = replace(sample_ir.analog_processes[0], statements=(branch,))
    module = replace(sample_ir, analog_processes=(process,))
    assert parse_ir_json(render_ir_json(module)) == module


@pytest.mark.parametrize("version", ["9.9", "1.13", "2.0", "1.", "01.0"])
def test_unknown_schema_versions_are_rejected_naming_the_version(sample_ir, version):
    data = json.loads(render_ir_json(sample_ir))
    data["schema_version"] = version
    with pytest.raises(IRValidationError, match=f"unsupported AMS-IR schema version '{version}'"):
        parse_ir_json(json.dumps(data))
