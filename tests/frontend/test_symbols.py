# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from amsforge.frontend.analyzer import analyze_source, analyze_text
from amsforge.frontend.diagnostics import SupportStatus
from amsforge.frontend.semantic import Domain, ValueType
from amsforge.frontend.source import SourcePosition, SourceSpan
from amsforge.frontend.symbols import Scope, Symbol
from amsforge.frontend.syntax import PortDirection

CORPUS = Path(__file__).parent / "corpus"


@pytest.mark.parametrize("operator", ["+", "-", "!", "~"])
def test_unary_identifier_resolves_parameter(operator):
    result = analyze_text(
        f"module m; electrical out; parameter integer gain=1; "
        f"analog begin if ({operator}gain) I(out)<+ 1; end endmodule",
        path="unary.vams",
    )

    assert not result.diagnostics
    expression = next(
        item for item in result.semantic_ast.expressions if item.kind == "unary"
    )
    assert expression.operator == operator
    assert expression.operands[0].resolved_symbol.name == "gain"


def test_scope_resolves_symbols_and_rejects_duplicate_definitions():
    span = SourceSpan("scope.vams", SourcePosition(0, 1, 1), SourcePosition(5, 1, 6))
    symbol = Symbol("x", "variable", ValueType.REAL, Domain.NONE, span)
    scope = Scope()

    assert scope.define(symbol) is None
    diagnostic = scope.define(symbol)

    assert scope.resolve("x") is symbol
    assert diagnostic.code == "AF2001"
    with pytest.raises(FrozenInstanceError):
        symbol.name = "y"


def test_duplicate_real_declaration_reports_af2001():
    result = analyze_text(
        "module dup(a); input a; electrical a; real x; real x; "
        "analog begin V(a) <+ x; end endmodule",
        path="dup.vams",
    )

    assert [item.code for item in result.diagnostics] == ["AF2001"]


def test_matching_port_and_electrical_declaration_merge_facets():
    result = analyze_text(
        "module m(in, out); input in; output out; electrical in, out; "
        "analog begin V(out) <+ V(in); end endmodule",
        path="ports.vams",
    )

    assert not result.diagnostics
    assert [(symbol.name, symbol.domain) for symbol in result.semantic_ast.symbols] == [
        ("in", Domain.ANALOG), ("out", Domain.ANALOG)
    ]
    assert [symbol.port_direction for symbol in result.semantic_ast.symbols] == [
        PortDirection.INPUT, PortDirection.OUTPUT
    ]


def test_inout_direction_survives_electrical_facet_merge():
    result = analyze_text(
        "module m(a); inout a; electrical a; endmodule", path="inout.vams"
    )

    assert result.semantic_ast.symbols[0].port_direction is PortDirection.INOUT


def test_conflicting_port_directions_are_rejected_at_conflicting_declaration():
    source = "module m(a); input a; output a; electrical a; endmodule"
    result = analyze_text(source, path="direction_conflict.vams")

    diagnostic = next(item for item in result.diagnostics if item.code == "AF2001")
    assert diagnostic.span.start.offset == source.index("output")
    assert "direction" in diagnostic.message


def test_references_retain_resolved_symbols_and_inferred_numeric_types():
    result = analyze_text(
        "module m(a); electrical a; real gain; integer n; "
        "analog begin V(a) <+ gain * n + 1.5; end endmodule",
        path="types.vams",
    )

    assert not result.diagnostics
    refs = [node for node in result.semantic_ast.expressions if node.kind == "reference"]
    assert [(node.resolved_symbol.name, node.resolved_symbol.value_type) for node in refs] == [
        ("a", ValueType.REAL), ("gain", ValueType.REAL), ("n", ValueType.INTEGER)
    ]
    assert any(node.value_type is ValueType.REAL for node in result.semantic_ast.expressions)
    assert any(
        node.kind == "call:V" and node.value_type is ValueType.REAL and node.domain is Domain.ANALOG
        for node in result.semantic_ast.expressions
    )
    assert all(node.support_status is SupportStatus.SUPPORTED for node in result.semantic_ast.expressions)


def test_comparison_expression_is_boolean():
    result = analyze_text(
        "module m; electrical out; real x; analog begin V(out) <+ x > 0; end endmodule",
        path="comparison.vams",
    )

    assert any(
        node.kind == "binary" and node.value_type is ValueType.BOOLEAN
        for node in result.semantic_ast.expressions
    )


def test_invalid_expression_type_reports_af2003():
    result = analyze_text(
        'module m; real x; analog begin V(x) <+ "text" + 1; end endmodule',
        path="bad_type.vams",
    )

    assert [item.code for item in result.diagnostics if item.code.startswith("AF2")] == ["AF2003"]


@pytest.mark.parametrize(
    ("statement", "decls", "want"),
    [
        ('V(out) <+ "text";', "electrical out;", ["AF2003"]),
        ("x = \"text\";", "real x;", ["AF2003"]),
        ("V(out) <+ missing;", "electrical out;", ["AF2002"]),
        ("x = missing;", "real x;", ["AF2002"]),
        ("V(out) <+ mystery();", "electrical out;", ["AF2003"]),
        ("x = mystery();", "real x;", ["AF2003"]),
    ],
)
def test_unknown_values_in_contributions_and_assignments_are_invalid(statement, decls, want):
    result = analyze_text(
        f"module m; {decls} analog begin {statement} end endmodule",
        path="unknown_value.vams",
    )

    assert [item.code for item in result.diagnostics if item.code.startswith("AF2")] == want


@pytest.mark.parametrize(
    ("nested_statements", "expected_count"),
    [
        ("if (cond) p = 1; else p = 2;", 2),
        ("case (sel) 0: p = 1; default: p = 2; endcase", 2),
        ("#1 p = 3;", 1),
    ],
)
def test_parameter_assignment_targets_are_checked_recursively(nested_statements, expected_count):
    result = analyze_text(
        "module m; parameter integer p = 0; integer cond, sel; "
        f"analog begin {nested_statements} end endmodule",
        path="nested_target.vams",
    )

    assert [item.code for item in result.diagnostics].count("AF2004") == expected_count


@pytest.mark.parametrize(
    ("nested_statement", "expected_count"),
    [
        ("case (sel) 0: x = mystery(); default: x = 2; endcase", 1),
        ("#1 x = mystery();", 1),
    ],
)
def test_unknown_assignment_values_are_checked_inside_case_and_delay(nested_statement, expected_count):
    result = analyze_text(
        "module m; real x; integer sel; analog begin "
        f"{nested_statement} end endmodule",
        path="nested_unknown.vams",
    )

    assert [item.code for item in result.diagnostics].count("AF2003") == expected_count


def test_event_conditionals_retain_typed_nested_branch_boundaries():
    result = analyze_text(
        "module m; integer x; initial if (x != 0 && !(x == 2)) "
        "case (x) 1,2: x=3; default: x=4; endcase else x=5; endmodule",
        path="nested_conditionals.vams",
    )

    assert result.semantic_module is not None
    outer_if = result.semantic_module.processes[0].statements[0]
    assert outer_if.kind == "if"
    assert len(outer_if.then_statements) == 1
    nested_case = outer_if.then_statements[0]
    assert nested_case.kind == "case"
    assert len(nested_case.case_items) == 2
    assert len(nested_case.case_items[0].labels) == 2
    assert nested_case.case_items[1].labels is None
    assert all(label.value_type is ValueType.INTEGER for label in nested_case.case_items[0].labels)
    condition = next(item for item in result.semantic_ast.expressions if item.operator == "&&")
    assert condition.value_type is ValueType.BOOLEAN
    assert not result.diagnostics


@pytest.mark.parametrize(
    ("conditional", "want_type", "want_codes"),
    [
        ("1 ? 2 : 3.5", ValueType.REAL, []),
        ('"bad" ? 2 : 3', ValueType.INTEGER, ["AF2003"]),
        ('1 ? "bad" : 3', ValueType.UNKNOWN, ["AF2003"]),
        ("missing ? 2 : 3", ValueType.INTEGER, ["AF2002"]),
    ],
)
def test_conditional_expression_validates_condition_and_branches(conditional, want_type, want_codes):
    result = analyze_text(
        f"module m; electrical out; analog begin V(out) <+ ({conditional}); end endmodule",
        path="conditional.vams",
    )

    node = next(item for item in result.semantic_ast.expressions if item.kind == "conditional")
    assert node.value_type is want_type
    assert [item.code for item in result.diagnostics] == want_codes


def test_merged_port_symbol_span_points_to_actual_declaration():
    source = "module m(a); input a; electrical a; endmodule"
    result = analyze_text(source, path="merged_span.vams")
    symbol = result.semantic_ast.symbols[0]

    assert source[symbol.span.start.offset:symbol.span.end.offset] == "a"
    assert symbol.span.start.offset == source.rindex("a")


def test_undefined_reference_reports_af2002_at_reference_span():
    result = analyze_source(CORPUS / "invalid_undefined_symbol.vams")

    diagnostic = next(item for item in result.diagnostics if item.code == "AF2002")
    assert diagnostic.construct == "gain"
    assert diagnostic.span.start.line == 6


def test_invalid_contribution_target_reports_af2004():
    result = analyze_text(
        "module m; real x; analog begin x <+ 1; end endmodule",
        path="bad_target.vams",
    )

    diagnostic = next(item for item in result.diagnostics if item.code == "AF2004")
    assert diagnostic.construct == "contribution target"
    assert diagnostic.span.start.line == 1


def test_reordering_unrelated_declarations_keeps_resolution_and_diagnostic_order():
    first = analyze_text(
        "module m; real gain; integer count; analog begin V(out) <+ missing + gain; end endmodule",
        path="order.vams",
    )
    second = analyze_text(
        "module m; integer count; real gain; analog begin V(out) <+ missing + gain; end endmodule",
        path="order.vams",
    )

    resolved = lambda result: [
        (item.resolved_symbol.name, item.resolved_symbol.value_type)
        for item in result.semantic_ast.expressions
        if item.resolved_symbol is not None
    ]
    assert resolved(first) == resolved(second) == [("gain", ValueType.REAL)]
    assert [(item.code, item.construct) for item in first.diagnostics] == [
        ("AF2002", "out"), ("AF2002", "missing")
    ]
    assert [(item.code, item.construct) for item in second.diagnostics] == [
        ("AF2002", "out"), ("AF2002", "missing")
    ]
