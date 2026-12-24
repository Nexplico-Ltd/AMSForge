# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from dataclasses import replace
from pathlib import Path

import pytest

from amsforge.frontend.analyzer import analyze_source, analyze_text
from amsforge.frontend.diagnostics import SupportStatus
from amsforge.ir import IRBuildError, build_analog_ir, validate_ir
from amsforge.ir.model import IRContribution, IRIf
from amsforge.frontend.syntax import PortDirection


def _build(source):
    return build_analog_ir(analyze_text(source, "model.vams"))


def _expressions(expr):
    yield expr
    for operand in expr.operands:
        yield from _expressions(operand)


def _nodes(module):
    yield module
    for declaration in module.declarations:
        yield declaration
        if declaration.initializer is not None:
            yield from _expressions(declaration.initializer)
    for process in module.analog_processes:
        yield process
        yield from _statement_nodes(process.statements)


def _statement_nodes(statements):
    for statement in statements:
        yield statement
        if isinstance(statement, IRContribution):
            yield from _expressions(statement.target)
            yield from _expressions(statement.value)
        else:
            yield from _expressions(statement.condition)
            yield from _statement_nodes(statement.then_statements)
            yield from _statement_nodes(statement.else_statements)


def test_basic_analog_model_builds_source_mapped_ir():
    source = ("module m(a,out); input a; output out; electrical a,out; "
              "parameter real gain=2.0; analog begin V(out)<+gain*V(a); end endmodule")
    module = _build(source)
    assert module.schema_version == "1.1"
    assert module.ports == ("a", "out")
    assert [(item.name, item.kind) for item in module.declarations] == [
        ("a", "port"), ("out", "port"), ("gain", "parameter")
    ]
    assert module.declarations[2].initializer.literal_value == 2.0
    contribution = module.analog_processes[0].statements[0]
    assert contribution.target.kind == "probe_v"
    assert contribution.target.operands[0].symbol == "out"
    assert contribution.value.operator == "*"
    assert contribution.value.operands[0].symbol == "gain"
    assert contribution.value.operands[1].kind == "probe_v"
    assert contribution.span.path == "model.vams"
    assert all(
        node.span.path == "model.vams"
        and 0 <= node.span.start.offset <= node.span.end.offset <= len(source)
        and node.span.start.line >= 1 and node.span.start.column >= 1
        and node.span.end.line >= 1 and node.span.end.column >= 1
        for node in _nodes(module)
    )
    assert source[contribution.span.start.offset:contribution.span.end.offset] == "V(out)<+gain*V(a);"
    ids = [node.id for node in _nodes(module) if hasattr(node, "id")]
    assert len(ids) == len(set(ids))
    assert validate_ir(module) is None
    assert _build(source) == module


def test_grouped_port_directions_propagate_to_every_ir_declaration():
    module = _build(
        "module m(a,b,c); input a,b; output c; electrical a,b,c; "
        "analog begin V(c)<+V(a); end endmodule"
    )

    assert [(item.name, item.port_direction) for item in module.declarations] == [
        ("a", PortDirection.INPUT), ("b", PortDirection.INPUT),
        ("c", PortDirection.OUTPUT),
    ]


def test_inout_direction_propagates_to_ir_declaration():
    module = _build("module m(a); inout a; electrical a; endmodule")

    assert module.declarations[0].port_direction is PortDirection.INOUT


def test_supported_corpus_builds_end_to_end():
    source = Path(__file__).parents[1] / "frontend" / "corpus" / "supported_basic.vams"
    module = build_analog_ir(analyze_source(source))
    assert module.name == "gain"
    assert module.ports == ("in", "out")
    assert validate_ir(module) is None


def test_ids_follow_source_order_when_parameter_follows_analog_process():
    source = (
        "module m(a); output a; electrical a; "
        "analog begin V(a)<+1; end "
        "parameter real gain=2.0; endmodule"
    )
    module = _build(source)
    assert [(item.name, item.id) for item in module.declarations] == [
        ("a", "d0"), ("gain", "d1")
    ]
    assert len(module.analog_processes) == 1
    process = module.analog_processes[0]
    initializer = module.declarations[1].initializer
    assert process.id == "p0"
    assert process.statements[0].id == "s0"
    assert process.statements[0].target.id == "e0"
    assert process.statements[0].target.operands[0].id == "e1"
    assert process.statements[0].value.id == "e2"
    assert initializer.id == "e3"
    assert source[process.statements[0].value.span.start.offset:process.statements[0].value.span.end.offset] == "1"
    assert source[initializer.span.start.offset:initializer.span.end.offset] == "2.0"
    assert validate_ir(module) is None


def test_conditional_unary_two_terminal_probes_and_transition():
    module = _build(
        "module m; electrical a,b,out; analog begin "
        "if (V(a,b)>0) V(out,b)<+transition(-(I(a,b)>0 ? 1.0 : 0.0),0,1); "
        "else I(out)<+ +V(a); end endmodule"
    )
    branch = module.analog_processes[0].statements[0]
    assert isinstance(branch, IRIf)
    assert branch.condition.operator == ">"
    assert len(branch.condition.operands[0].operands) == 2
    value = branch.then_statements[0].value
    assert value.kind == "transition"
    assert value.operands[0].operator == "-"
    conditional = value.operands[0].operands[0]
    assert conditional.kind == "conditional"
    assert conditional.operands[0].operands[0].kind == "probe_i"
    assert len(conditional.operands[0].operands[0].operands) == 2
    assert branch.else_statements[0].target.kind == "probe_i"
    assert branch.else_statements[0].value.operator == "+"
    assert validate_ir(module) is None


def test_nested_if_and_integer_transition_result():
    module = _build(
        "module m; electrical a; analog begin "
        "if (1) if (V(a)>0) V(a)<+transition(1,0,1); "
        "else V(a)<+0; end endmodule"
    )
    outer = module.analog_processes[0].statements[0]
    inner = outer.then_statements[0]
    assert isinstance(outer, IRIf) and isinstance(inner, IRIf)
    assert inner.then_statements[0].value.kind == "transition"
    assert inner.then_statements[0].value.value_type.value == "real"
    assert len(inner.else_statements) == 1
    assert validate_ir(module) is None


@pytest.mark.parametrize("expression", [
    "2*transition(1,0,1)",
    "(1 ? transition(1,0,1) : 0)",
])
def test_transition_real_type_propagates_to_parent_expression(expression):
    source = f"module m; electrical a; analog begin V(a)<+{expression}; end endmodule"
    result = analyze_text(source, "model.vams")
    semantic_value = result.semantic_module.processes[0].statements[0].expressions[1]
    assert semantic_value.value_type.value == "real"
    semantic_transition = next(
        node for node in _semantic_expressions(semantic_value)
        if node.kind == "call:transition"
    )
    assert semantic_transition.value_type.value == "real"
    module = build_analog_ir(result)
    value = module.analog_processes[0].statements[0].value
    assert value.value_type.value == "real"
    assert next(node for node in _expressions(value) if node.kind == "transition").value_type.value == "real"
    assert validate_ir(module) is None


def _semantic_expressions(expr):
    yield expr
    for operand in expr.operands:
        yield from _semantic_expressions(operand)


@pytest.mark.parametrize("source,status", [
    ("module m; electrical a; real state; always @state begin state=1; end "
     "analog begin V(a)<+state; end endmodule", SupportStatus.DEFERRED),
    ("module m; electrical a; real state; always @state begin state=1; end "
     "analog begin V(a)<+state; end endmodule", SupportStatus.DEFERRED),
    ("module m; electrical a; analog begin V(a)<+cross(V(a),0); end endmodule", SupportStatus.DEFERRED),
    ("module m; electrical a; analog begin V(a)<+laplace_nd(1,1); end endmodule", SupportStatus.UNSUPPORTED),
    ("module m; electrical a; analog begin V(a)<+{1,2}; end endmodule", SupportStatus.UNSUPPORTED),
    ("module m; electrical a; analog begin a<+1; end endmodule", SupportStatus.INVALID),
    ("module m; electrical a; analog begin V(a)<+missing; end endmodule", SupportStatus.INVALID),
])
def test_frontend_rejection_preserves_diagnostic(source, status):
    result = analyze_text(source, "model.vams")
    with pytest.raises(IRBuildError) as error:
        build_analog_ir(result)
    assert error.value.diagnostic in result.diagnostics
    assert error.value.diagnostic.support_status is status


@pytest.mark.parametrize("source", [
    "module m; parameter real gain=gain; endmodule",
    "module m; parameter real gain=bias; parameter real bias=gain; endmodule",
])
def test_cyclic_source_parameters_fail_build_at_cycle_reference(source):
    result = analyze_text(source, "model.vams")
    with pytest.raises(IRBuildError, match="parameter dependency cycle") as error:
        build_analog_ir(result)
    assert error.value.diagnostic.code == "AF5002"
    assert error.value.diagnostic.span.path == "model.vams"
    reference = source.rfind("gain")
    assert error.value.diagnostic.span.start.offset == reference


def test_undeclared_header_port_is_rejected_with_own_span():
    with pytest.raises(IRBuildError) as error:
        _build("module m(a); endmodule")
    assert error.value.diagnostic.code.startswith("AF5")
    assert error.value.diagnostic.span.path == "model.vams"
    assert "port" in error.value.diagnostic.message


@pytest.mark.parametrize("value", ["1 << 2", "1 & 1", "~1"])
def test_frontend_supported_but_unmapped_operator_is_rejected(value):
    result = analyze_text(f"module m; electrical a; analog begin V(a)<+{value}; end endmodule", "model.vams")
    assert result.semantic_module.support_status is SupportStatus.SUPPORTED
    with pytest.raises(IRBuildError) as error:
        build_analog_ir(result)
    assert error.value.diagnostic.code.startswith("AF5")
    assert error.value.diagnostic.span.path == "model.vams"
    assert error.value.diagnostic.span.start.offset == result.semantic_module.processes[0].statements[0].expressions[1].span.start.offset


def test_supported_semantic_statement_without_mapping_is_rejected():
    result = analyze_text("module m; electrical a; analog begin V(a)<+1; end endmodule", "model.vams")
    process = result.semantic_module.processes[0]
    statement = replace(process.statements[0], kind="future_statement")
    module = replace(result.semantic_module, processes=(replace(process, statements=(statement,)),))
    with pytest.raises(IRBuildError) as error:
        build_analog_ir(replace(result, semantic_module=module))
    assert error.value.diagnostic.code.startswith("AF5")
    assert error.value.diagnostic.span == statement.span


def test_parse_failure_preserves_frontend_diagnostic():
    result = analyze_text("module m", "model.vams")
    with pytest.raises(IRBuildError) as error:
        build_analog_ir(result)
    assert error.value.diagnostic is result.diagnostics[0]


def test_semantic_status_blocks_build_even_without_diagnostic_list():
    result = analyze_text(
        "module m; electrical a; analog begin V(a)<+laplace_nd(1,1); end endmodule",
        "model.vams",
    )
    with pytest.raises(IRBuildError) as error:
        build_analog_ir(replace(result, diagnostics=()))
    assert error.value.diagnostic.code == "AF3003"
    assert error.value.diagnostic.support_status is SupportStatus.UNSUPPORTED
    assert error.value.diagnostic.span.path == "model.vams"
