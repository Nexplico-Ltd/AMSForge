# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from amsforge.frontend.diagnostics import SupportStatus
from amsforge.frontend.analyzer import analyze_source, analyze_text
from amsforge.frontend.semantic import (
    Domain,
    SemanticExpr,
    SemanticModule,
    SemanticProcess,
    SemanticStatement,
    ValueType,
)
from amsforge.frontend.source import SourcePosition, SourceSpan

CORPUS = Path(__file__).parent / "corpus"


@pytest.fixture
def span():
    return SourceSpan(
        "model.vams",
        SourcePosition(0, 1, 1),
        SourcePosition(8, 1, 9),
    )


def test_semantic_nodes_are_immutable_source_located_and_tuple_backed(span):
    expression = SemanticExpr(
        "literal", ValueType.REAL, Domain.NONE, (), span, SupportStatus.SUPPORTED
    )
    statement = SemanticStatement(
        "contribution", (expression,), (), (), span, SupportStatus.SUPPORTED
    )
    process = SemanticProcess(
        "analog", Domain.ANALOG, (statement,), (), (), span, SupportStatus.SUPPORTED
    )
    module = SemanticModule(
        "m", (), (), (process,), span, SupportStatus.SUPPORTED
    )

    assert all(node.span == span for node in (expression, statement, process, module))
    assert isinstance(process.statements, tuple)
    assert isinstance(statement.expressions, tuple)
    with pytest.raises(FrozenInstanceError):
        expression.kind = "reference"
    with pytest.raises(FrozenInstanceError):
        module.name = "changed"


def test_semantic_nodes_require_source_spans(span):
    with pytest.raises(TypeError):
        SemanticExpr("literal", ValueType.REAL, Domain.NONE, (), SupportStatus.SUPPORTED)


@pytest.mark.parametrize("node_kind", ["expression", "statement", "process", "module"])
def test_semantic_nodes_reject_string_support_status(node_kind, span):
    constructors = {
        "expression": lambda: SemanticExpr(
            "literal", ValueType.REAL, Domain.NONE, (), span, "deferred"
        ),
        "statement": lambda: SemanticStatement(
            "assignment", (), (), (), span, "deferred"
        ),
        "process": lambda: SemanticProcess(
            "initial", Domain.EVENT, (), (), (), span, "deferred"
        ),
        "module": lambda: SemanticModule(
            "m", (), (), (), span, "deferred"
        ),
    }

    with pytest.raises(TypeError, match="SupportStatus"):
        constructors[node_kind]()


def test_semantic_process_carries_support_milestone_and_dependencies(span):
    process = SemanticProcess(
        "initial", Domain.EVENT, (), ("input",), ("state",), span,
        SupportStatus.DEFERRED, "v0.2",
    )

    assert (process.reads, process.writes) == (("input",), ("state",))
    assert process.target_milestone == "v0.2"


def test_semantic_ast_keeps_resolved_symbol_annotations(span):
    from amsforge.frontend.semantic import SemanticAST

    assert "resolved_symbol" in SemanticExpr.__dataclass_fields__
    assert "symbols" in SemanticAST.__dataclass_fields__


def test_supported_analog_process_has_analog_domain_and_dependencies():
    result = analyze_source(CORPUS / "supported_basic.vams")
    process = result.semantic_module.processes[0]

    assert process.domain is Domain.ANALOG
    assert process.support_status is SupportStatus.SUPPORTED
    assert process.reads == ("gain", "in")
    assert process.writes == ("out",)


def test_dependencies_preserve_first_source_occurrence_and_skip_call_names():
    result = analyze_text(
        "module m; electrical a, b, out; real gain; analog begin "
        "V(out) <+ gain * V(b, a) + gain + V(a); end endmodule"
    )
    process = result.semantic_module.processes[0]

    assert process.reads == ("gain", "b", "a")
    assert process.writes == ("out",)
    assert process.statements[0].reads == process.reads


def test_event_assignment_tracks_reads_and_writes():
    result = analyze_text(
        "module m; integer x, y; initial begin x = y + x; end endmodule"
    )
    process = result.semantic_module.processes[0]

    assert process.domain is Domain.EVENT
    assert process.reads == ("y", "x")
    assert process.writes == ("x",)


def test_parse_failure_gates_semantic_passes():
    result = analyze_source(CORPUS / "invalid_syntax.vams")

    assert result.semantic_ast is None
    assert result.semantic_module is None
    assert all(d.code.startswith("AF1") for d in result.diagnostics)


def test_undefined_reference_marks_expression_process_and_module_invalid():
    result = analyze_text(
        "module m; electrical out; analog begin V(out) <+ missing; end endmodule"
    )

    missing = next(item for item in result.semantic_ast.expressions if item.kind == "reference" and item.resolved_symbol is None)
    assert missing.support_status is SupportStatus.INVALID
    assert result.semantic_module.processes[0].support_status is SupportStatus.INVALID
    assert result.semantic_module.support_status is SupportStatus.INVALID


def test_edge_sensitive_event_process_reads_trigger_and_rhs_in_source_order():
    result = analyze_text(
        "module m; integer clk, q, data; always @(posedge clk) q <= data; endmodule"
    )

    process = result.semantic_module.processes[0]
    assert process.domain is Domain.EVENT
    assert process.reads == ("clk", "data")
    assert process.writes == ("q",)
    assert process.support_status is SupportStatus.SUPPORTED
    assert process.trigger.symbol == "clk"
    assert not result.diagnostics


def test_reg_edge_is_rejected_and_bare_sensitivity_remains_deferred():
    reg = analyze_text("module m; reg clk, q; always @(posedge clk) q <= 1; endmodule")
    assert reg.semantic_module.processes[0].support_status is SupportStatus.INVALID
    assert any(item.code == "AF2009" for item in reg.diagnostics)

    bare = analyze_text("module m; integer clk, q; always @clk q <= 1; endmodule")
    assert bare.semantic_module.processes[0].support_status is SupportStatus.DEFERRED


def test_analog_semantics_retain_operations_and_branches():
    result = analyze_text(
        "module m; electrical a, out; parameter real gain=2.0; "
        "analog begin if (V(a)>0) V(out)<+gain*V(a); "
        "else V(out)<+0; end endmodule"
    )
    module = result.semantic_module
    parameter = next(item for item in module.declarations
                     if item.declaration_kind == "parameter")
    assert parameter.expressions[0].literal_value == 2.0
    branch = module.processes[0].statements[0]
    assert branch.kind == "if" and branch.expressions[0].operator == ">"
    assert branch.expressions[0].operands[0].kind == "call:V"
    assert branch.expressions[0].operands[0].operands[0].resolved_symbol.name == "a"
    assert len(branch.then_statements) == len(branch.else_statements) == 1
    assert len(module.processes[0].statements) == 1
    contribution = branch.then_statements[0]
    assert contribution.expressions[0].kind == "call:V"
    assert contribution.expressions[0].operands[0].resolved_symbol.name == "out"
    assert contribution.expressions[1].operator == "*"
    assert contribution.expressions[1].operands[1].operands[0].resolved_symbol.name == "a"
    assert branch.else_statements[0].expressions[1].literal_value == 0
    assert module.processes[0].reads == ("a", "gain")
    assert module.processes[0].writes == ("out",)


def test_nested_unsupported_statement_marks_parent_if_and_process_unsupported():
    result = analyze_text(
        "module m; electrical a; analog begin "
        "if (1) V(a)<+laplace_nd(1,1); end endmodule"
    )
    process = result.semantic_module.processes[0]
    branch = process.statements[0]

    assert branch.then_statements[0].support_status is SupportStatus.UNSUPPORTED
    assert branch.support_status is SupportStatus.UNSUPPORTED
    assert process.support_status is SupportStatus.UNSUPPORTED


def test_semantic_declarations_retain_port_direction_for_each_name():
    from amsforge.frontend.syntax import PortDirection

    result = analyze_text(
        "module m(a,b,c); input a,b; output c; electrical a,b,c; endmodule",
        path="semantic_ports.vams",
    )

    port_declarations = [
        item for item in result.semantic_module.declarations if item.declaration_kind == "port"
    ]
    assert [item.port_direction for item in port_declarations] == [
        PortDirection.INPUT, PortDirection.INPUT, PortDirection.OUTPUT
    ]


def test_indexed_assignment_index_expression_is_kept_in_semantic_inventory():
    result = analyze_text(
        "module m; integer x, i; initial x[i] = 1; endmodule", "index.vams"
    )
    process = result.semantic_module.processes[0]
    assignment = process.statements[0]

    assert assignment.support_status is SupportStatus.INVALID
    assert assignment.reads == ("i",)
    assert process.reads == ("i",)
    assert any(
        item.kind == "reference" and item.resolved_symbol.name == "i"
        for item in result.semantic_ast.expressions
    )
