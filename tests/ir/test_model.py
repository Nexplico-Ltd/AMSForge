# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import json
from dataclasses import FrozenInstanceError, replace

import pytest

from amsforge.frontend.semantic import Domain, ValueType
from amsforge.frontend.source import SourcePosition, SourceSpan
from amsforge.ir.codec import parse_ir_json, render_ir_json
from amsforge.ir.model import IRExpr, IRIf
from amsforge.ir.validate import IRValidationError, validate_ir
from amsforge.frontend.syntax import PortDirection


def _contribution(module):
    return module.analog_processes[0].statements[0]


def _replace_statement(module, statement):
    process = replace(module.analog_processes[0], statements=(statement,))
    return replace(module, analog_processes=(process,))


def test_sample_ir_validates_and_is_immutable(sample_ir):
    assert validate_ir(sample_ir) is None
    with pytest.raises(FrozenInstanceError):
        sample_ir.name = "changed"


def test_event_processes_default_preserves_positional_module_construction(sample_ir):
    assert sample_ir.event_processes == ()
    assert sample_ir.bridges == ()


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda m: replace(m, declarations=(replace(m.declarations[0], id="e0"),)), "duplicate.*id"),
        (lambda m: _replace_statement(m, replace(_contribution(m), target=replace(
            _contribution(m).target, operands=(replace(_contribution(m).target.operands[0], symbol="missing"),)
        ))), "unknown reference"),
        (lambda m: _replace_statement(m, replace(_contribution(m), value=IRExpr(
            "e3", "unary", ValueType.INTEGER, m.span,
            operands=(_contribution(m).value,), operator="??"
        ))), "operator"),
        (lambda m: replace(m, span=None), "span"),
    ],
)
def test_invalid_nodes_are_rejected(sample_ir, change, message):
    with pytest.raises(IRValidationError, match=message):
        validate_ir(change(sample_ir))


def test_probe_rejects_non_electrical_reference(sample_ir):
    declaration = replace(sample_ir.declarations[0], kind="real", domain=Domain.NONE)
    with pytest.raises(IRValidationError, match="electrical"):
        validate_ir(replace(sample_ir, declarations=(declaration,)))


def test_probe_rejects_generic_analog_declaration(sample_ir):
    declaration = replace(sample_ir.declarations[0], kind="net")
    with pytest.raises(IRValidationError, match="electrical"):
        validate_ir(replace(sample_ir, declarations=(declaration,)))


def test_declaration_rejects_untyped_string_enum(sample_ir):
    declaration = replace(sample_ir.declarations[0], value_type="real")
    with pytest.raises(IRValidationError, match="value type"):
        validate_ir(replace(sample_ir, declarations=(declaration,)))


def test_analog_port_must_be_real(sample_ir):
    declaration = replace(sample_ir.declarations[0], kind="port", value_type=ValueType.INTEGER)
    with pytest.raises(IRValidationError, match="analog port"):
        validate_ir(replace(sample_ir, declarations=(declaration,)))


def test_conditional_and_if_validate_with_typed_operands(sample_ir):
    statement = _contribution(sample_ir)
    condition = IRExpr("e3", "literal", ValueType.INTEGER, sample_ir.span, literal_value=1)
    branch = IRIf("s1", condition, (statement,), (), sample_ir.span)
    assert validate_ir(_replace_statement(sample_ir, branch)) is None


@pytest.mark.parametrize("bad_span", [
    SourceSpan("", SourcePosition(0, 1, 1), SourcePosition(5, 1, 6)),
    SourceSpan("m.vams", SourcePosition(5, 1, 6), SourcePosition(0, 1, 1)),
    SourceSpan("m.vams", SourcePosition(0, 0, 1), SourcePosition(5, 1, 6)),
])
def test_malformed_spans_are_rejected(sample_ir, bad_span):
    with pytest.raises(IRValidationError, match="span"):
        validate_ir(replace(sample_ir, span=bad_span))


def test_unexplained_payload_is_rejected(sample_ir):
    statement = _contribution(sample_ir)
    value = replace(statement.value, symbol="a")
    with pytest.raises(IRValidationError, match="payload"):
        validate_ir(_replace_statement(sample_ir, replace(statement, value=value)))


def test_parameter_initializer_cannot_read_analog_node(sample_ir):
    initializer = IRExpr("e3", "reference", ValueType.REAL, sample_ir.span, symbol="a")
    parameter = replace(sample_ir.declarations[0], id="d1", name="gain", kind="parameter",
                        domain=Domain.NONE, initializer=initializer)
    with pytest.raises(IRValidationError, match="parameter initializer"):
        validate_ir(replace(sample_ir, declarations=(*sample_ir.declarations, parameter)))


def _parameter_with_reference(sample_ir, node_id, name, symbol):
    reference = IRExpr(f"{node_id}e", "reference", ValueType.REAL,
                       sample_ir.span, symbol=symbol)
    return replace(sample_ir.declarations[0], id=node_id, name=name,
                   kind="parameter", value_type=ValueType.REAL,
                   domain=Domain.NONE, initializer=reference)


@pytest.mark.parametrize("cycle", ["direct", "indirect"])
def test_parameter_dependency_cycles_are_rejected_at_cycle_reference(sample_ir, cycle):
    if cycle == "direct":
        parameters = (_parameter_with_reference(sample_ir, "d1", "gain", "gain"),)
    else:
        parameters = (
            _parameter_with_reference(sample_ir, "d1", "gain", "bias"),
            _parameter_with_reference(sample_ir, "d2", "bias", "gain"),
        )
    with pytest.raises(IRValidationError, match="parameter dependency cycle") as error:
        validate_ir(replace(sample_ir, declarations=(*sample_ir.declarations, *parameters)))
    assert error.value.span == parameters[-1].initializer.span


def test_acyclic_parameter_dependencies_are_valid(sample_ir):
    base = replace(sample_ir.declarations[0], id="d1", name="base",
                   kind="parameter", domain=Domain.NONE,
                   initializer=IRExpr("e3", "literal", ValueType.REAL,
                                       sample_ir.span, literal_value=2.0))
    derived = _parameter_with_reference(sample_ir, "d2", "derived", "base")
    assert validate_ir(replace(sample_ir, declarations=(sample_ir.declarations[0], base, derived))) is None


def test_decoded_parameter_dependency_cycle_is_rejected(sample_ir):
    parameter = _parameter_with_reference(sample_ir, "d1", "gain", "gain")
    data = json.loads(render_ir_json(sample_ir))
    declaration = json.loads(json.dumps(data["declarations"][0]))
    declaration.update(id=parameter.id, name=parameter.name, kind="parameter",
                       domain="none", initializer={
                           "id": "e3", "kind": "reference", "value_type": "real",
                           "span": data["span"], "operands": [], "literal_value": None,
                           "symbol": "gain", "operator": None,
                       })
    data["declarations"].append(declaration)
    with pytest.raises(IRValidationError, match="parameter dependency cycle"):
        parse_ir_json(json.dumps(data))


def test_large_integer_does_not_overflow_finite_check(sample_ir):
    statement = _contribution(sample_ir)
    value = replace(statement.value, literal_value=10 ** 1000)
    assert validate_ir(_replace_statement(sample_ir, replace(statement, value=value))) is None


def test_two_terminal_current_probe_and_transition_are_valid(sample_ir):
    span = sample_ir.span
    second = replace(sample_ir.declarations[0], id="d1", name="b")
    a = IRExpr("e3", "reference", ValueType.REAL, span, symbol="a")
    b = IRExpr("e4", "reference", ValueType.REAL, span, symbol="b")
    target = IRExpr("e5", "probe_i", ValueType.REAL, span, operands=(a, b))
    value = IRExpr("e6", "transition", ValueType.REAL, span,
                   operands=(IRExpr("e7", "literal", ValueType.REAL, span, literal_value=1.0),))
    statement = replace(_contribution(sample_ir), target=target, value=value)
    module = replace(_replace_statement(sample_ir, statement), declarations=(*sample_ir.declarations, second))
    assert validate_ir(module) is None


def _with_unary_value(module, operator):
    contribution = _contribution(module)
    value = IRExpr("e3", "unary", ValueType.INTEGER, module.span,
                   operands=(contribution.value,), operator=operator)
    return _replace_statement(module, replace(contribution, value=value))


@pytest.mark.parametrize("field", ["declaration_kind", "unary_operator"])
def test_unhashable_constructed_payload_raises_validation_error(sample_ir, field):
    if field == "declaration_kind":
        module = replace(sample_ir, declarations=(replace(sample_ir.declarations[0], kind=[]),))
    else:
        module = _with_unary_value(sample_ir, [])
    with pytest.raises(IRValidationError):
        validate_ir(module)


@pytest.mark.parametrize("field", ["declaration_kind", "unary_operator"])
def test_unhashable_decoded_payload_raises_validation_error(sample_ir, field):
    module = _with_unary_value(sample_ir, "+") if field == "unary_operator" else sample_ir
    data = json.loads(render_ir_json(module))
    if field == "declaration_kind":
        data["declarations"][0]["kind"] = []
    else:
        data["analog_processes"][0]["statements"][0]["value"]["operator"] = []
    with pytest.raises(IRValidationError):
        parse_ir_json(json.dumps(data))


def test_declared_electrical_port_is_valid(sample_ir):
    declaration = replace(sample_ir.declarations[0], kind="port")
    module = replace(sample_ir, ports=("a",), declarations=(declaration,))
    assert validate_ir(module) is None
    assert parse_ir_json(render_ir_json(module)) == module


def test_electrical_input_port_cannot_be_contribution_target(sample_ir):
    declaration = replace(
        sample_ir.declarations[0], kind="port", port_direction=PortDirection.INPUT
    )
    contribution = replace(
        _contribution(sample_ir),
        span=SourceSpan(
            "m.vams", SourcePosition(1, 1, 2), SourcePosition(4, 1, 5)
        ),
    )
    module = replace(
        _replace_statement(sample_ir, contribution), ports=("a",), declarations=(declaration,)
    )

    with pytest.raises(IRValidationError, match="input port") as error:
        validate_ir(replace(module, schema_version="1.1"))
    assert error.value.span == contribution.span


@pytest.mark.parametrize("kind", ["electrical", "parameter"])
def test_module_ports_reject_non_port_declarations(sample_ir, kind):
    if kind == "parameter":
        parameter = replace(sample_ir.declarations[0], id="d1", name="gain",
                            kind="parameter", domain=Domain.NONE)
        module = replace(sample_ir, ports=("gain",),
                         declarations=(*sample_ir.declarations, parameter))
    else:
        module = replace(sample_ir, ports=("a",))
    with pytest.raises(IRValidationError, match="port"):
        validate_ir(module)


def test_decoded_ports_reject_internal_electrical_declaration(sample_ir):
    data = json.loads(render_ir_json(sample_ir))
    data["ports"] = ["a"]
    with pytest.raises(IRValidationError, match="port"):
        parse_ir_json(json.dumps(data))
