# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from dataclasses import FrozenInstanceError, fields, is_dataclass
from pathlib import Path

import pytest
from lark import Lark

from amsforge.frontend.diagnostics import SupportStatus
from amsforge.frontend.source import SourcePosition, SourceSpan
from amsforge.frontend.syntax import (
    AssignmentKind,
    DeclarationKind,
    PortDirection,
    ProcessKind,
    SyntaxAssignment,
    SyntaxBinary,
    SyntaxCall,
    SyntaxCase,
    SyntaxConditional,
    SyntaxContribution,
    SyntaxDeclaration,
    SyntaxIf,
    SyntaxLiteral,
    SyntaxModule,
    SyntaxDeclarator,
    SyntaxReference,
    SyntaxUnary,
)

CORPUS = Path(__file__).parent / "corpus"
GRAMMAR = Path(__file__).parents[2] / "src/amsforge/frontend/grammar.lark"


@pytest.mark.parametrize("operator", ["+", "-", "!", "~"])
def test_unary_identifier_retains_reference_and_source_span(operator):
    from amsforge.frontend.parser import parse_text

    source = f"module m; parameter integer gain=1; analog begin I(out)<+ {operator}gain; end endmodule"
    result = parse_text(source, "unary.vams")
    expression = result.module.processes[0].statements[0].value

    assert isinstance(expression, SyntaxUnary)
    assert expression.operator == operator
    assert isinstance(expression.operand, SyntaxReference)
    assert expression.operand.name == "gain"
    assert expression.operand.span.path == "unary.vams"
    start = source.index(f"{operator}gain")
    assert expression.span.start.offset == start
    assert expression.span.end.offset == start + 5
    assert expression.operand.span.start.offset == start + 1
    assert expression.operand.span.end.offset == start + 5


def _walk_values(value):
    """Yield nested values, including values stored in slotted dataclasses."""
    yield value
    if is_dataclass(value) and not isinstance(value, type):
        for field in fields(value):
            yield from _walk_values(getattr(value, field.name))
    elif isinstance(value, (tuple, list)):
        for item in value:
            yield from _walk_values(item)


@pytest.fixture(scope="module")
def grammar():
    return Lark(GRAMMAR.read_text(encoding="utf-8"), parser="lalr")


@pytest.mark.parametrize(
    "source_name",
    ["supported_basic.vams", "deferred_initial.vams", "unsupported_laplace.vams"],
)
def test_recognition_grammar_accepts_task_corpus(grammar, source_name):
    grammar.parse((CORPUS / source_name).read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    "body",
    [
        "real r; integer i; electrical a, b; parameter real p = 1.0; parameter integer n = 2;",
        "analog begin V(a) <+ V(a, b) + I(a); end",
        "analog begin if (V(a) > 0.0 && V(b) != 0.0) V(a) <+ transition(V(b), 1.0, 2.0); else V(a) <+ -V(b); end",
        "initial begin #5 state = 1; end always @(posedge clk or negedge rst) state <= state + 1;",
        "always @(timer(1.0)) begin case (state) 0: state = 1; default: state = 0; endcase end",
        "analog begin @(cross(V(a), 0)) V(a) <+ laplace_zp(V(a), {1.0}, {1.0}); end",
        "analog begin V(a) <+ state ? $foo(1) : timer(2.0); end",
        "function real custom(input real x); custom = x; endfunction",
        "discipline electrical_d; enddiscipline nature Voltage; endnature connectmodule bridge; endconnectmodule",
        "reg [3:0] packed_state; wire [1:0][2:0] unsupported_array;",
    ],
)
def test_recognition_grammar_accepts_m1_1_construct_matrix(grammar, body):
    grammar.parse(f"module matrix(a, b); input a, b; {body} endmodule")


def test_syntax_nodes_are_immutable_and_keep_source_spans():
    span = SourceSpan(
        path="model.vams",
        start=SourcePosition(offset=4, line=2, column=3),
        end=SourcePosition(offset=9, line=2, column=8),
    )
    module = SyntaxModule(
        name="gain",
        ports=("in", "out"),
        declarations=(),
        processes=(),
        span=span,
    )

    assert module.span == span
    with pytest.raises(FrozenInstanceError):
        module.name = "changed"


def test_declarators_preserve_name_dimensions_initializer_and_span_independently():
    first_span = SourceSpan(
        path="model.vams",
        start=SourcePosition(offset=10, line=2, column=1),
        end=SourcePosition(offset=20, line=2, column=11),
    )
    second_span = SourceSpan(
        path="model.vams",
        start=SourcePosition(offset=22, line=2, column=13),
        end=SourcePosition(offset=32, line=2, column=23),
    )
    first = SyntaxDeclarator(
        name="gain",
        dimensions=(),
        initializer=SyntaxLiteral(2.0, first_span),
        span=first_span,
    )
    second = SyntaxDeclarator(
        name="table",
        dimensions=(SyntaxLiteral(3, second_span),),
        initializer=SyntaxLiteral(1, second_span),
        span=second_span,
    )
    declaration = SyntaxDeclaration(
        kind=DeclarationKind.PARAMETER,
        data_type="real",
        declarators=(first, second),
        span=SourceSpan("model.vams", first_span.start, second_span.end),
    )

    assert declaration.declarators == (first, second)
    assert (first.name, first.dimensions, first.initializer, first.span) == (
        "gain", (), SyntaxLiteral(2.0, first_span), first_span
    )
    assert (second.name, len(second.dimensions), second.initializer, second.span) == (
        "table", 1, SyntaxLiteral(1, second_span), second_span
    )


def test_ast_contract_exposes_explicit_source_located_node_kinds():
    assert ProcessKind.ANALOG.value == "analog"
    assert ProcessKind.INITIAL.value == "initial"
    assert ProcessKind.ALWAYS.value == "always"
    assert all(
        "span" in node.__dataclass_fields__
        for node in (
            SyntaxDeclaration,
            SyntaxDeclarator,
            SyntaxContribution,
            SyntaxAssignment,
            SyntaxIf,
            SyntaxCall,
            SyntaxReference,
            SyntaxLiteral,
            SyntaxUnary,
            SyntaxBinary,
            SyntaxConditional,
        )
    )


def test_invalid_expression_reports_source_located_syntax_diagnostic():
    from amsforge.frontend.parser import parse_source

    result = parse_source(CORPUS / "invalid_syntax.vams")

    assert result.module is None
    assert result.diagnostics[0].code == "AF1001"
    assert result.diagnostics[0].support_status.value == "invalid"
    assert result.diagnostics[0].span.start.line == 6


def test_parser_does_not_expose_lark_objects():
    from amsforge.frontend.parser import parse_source

    result = parse_source(CORPUS / "supported_basic.vams")

    assert result.module is not None
    assert result.module.__class__.__module__.startswith("amsforge.")
    assert not any("lark" in type(value).__module__ for value in _walk_values(result.module))


def test_malformed_module_recovery_keeps_diagnostics_bounded():
    from amsforge.frontend.parser import parse_text

    source = """module broken(in, out);
  input in;
  output out;
  electrical in, out;
  analog begin
    V(out) <+ ;
  end
endmodule
module valid(a); electrical a; analog begin V(a) <+ 0; end endmodule
"""
    result = parse_text(source, "recovery.vams")

    assert result.module is None
    assert 1 <= len(result.diagnostics) <= 2
    assert all(diagnostic.code.startswith("AF100") for diagnostic in result.diagnostics)


def test_parser_uses_rule_spans_and_preserves_prefix_dimensions():
    from amsforge.frontend.parser import parse_text

    source = "module m;\n  reg [3:0] state;\n  analog begin V(state) <+ 0; end\nendmodule\n"
    result = parse_text(source, "spans.vams")

    assert result.module is not None
    declaration = result.module.declarations[0]
    declarator = declaration.declarators[0]
    assert declaration.span.start.line == 2
    assert source[declaration.span.start.offset:declaration.span.end.offset] == "reg [3:0] state;"
    assert source[declarator.span.start.offset:declarator.span.end.offset] == "state"
    assert len(declarator.dimensions) == 1
    assert result.module.processes[0].span.start.line == 3


def test_parser_preserves_nonblocking_kind_and_indexed_assignment_target():
    from amsforge.frontend.parser import parse_text
    source = "module m; integer x; initial x[0] <= 1; endmodule"

    result = parse_text(source, "indexed.vams")

    assert result.module is not None
    assignment = result.module.processes[0].statements[0]
    assert assignment.kind is AssignmentKind.NONBLOCKING
    assert len(assignment.indices) == 1
    assert assignment.indices[0].value == 0
    assert source[assignment.target.span.start.offset:assignment.target.span.end.offset] == "x[0]"


def test_indexed_target_span_skips_comment_brackets_and_covers_all_indices():
    from amsforge.frontend.parser import parse_text

    source = "module m; integer x; initial x /* [ ] */ [0][1] <= 1; endmodule"
    result = parse_text(source, "indexed_comment.vams")

    assert result.module is not None
    target = result.module.processes[0].statements[0].target
    assert source[target.span.start.offset:target.span.end.offset] == "x /* [ ] */ [0][1]"


@pytest.mark.parametrize("direction", ["input", "output", "inout"])
def test_parser_preserves_grouped_port_direction(direction):
    from amsforge.frontend.parser import parse_text

    result = parse_text(f"module m(a,b); {direction} electrical a, b; endmodule", "ports.vams")

    assert result.module is not None
    declaration = result.module.declarations[0]
    assert declaration.port_direction is PortDirection(direction)
    assert [item.name for item in declaration.declarators] == ["a", "b"]
    assert declaration.span.path == "ports.vams"


def test_parser_retains_generic_recognized_module_constructs_with_spans():
    from amsforge.frontend.parser import parse_text

    source = (
        "module m; function real f(input real x); f = x; endfunction "
        "discipline d; enddiscipline nature n; endnature "
        "connectmodule c; endconnectmodule endmodule"
    )
    result = parse_text(source, "constructs.vams")

    assert result.module is not None
    constructs = result.module.other_constructs
    assert [construct.kind for construct in constructs] == [
        "function", "discipline", "nature", "connectmodule"
    ]
    assert all(source[item.span.start.offset:item.span.end.offset].startswith(item.kind) for item in constructs)


def test_unterminated_input_uses_unterminated_diagnostic_code():
    from amsforge.frontend.parser import parse_text

    result = parse_text("module incomplete; analog begin", "incomplete.vams")

    assert result.module is None
    assert result.diagnostics[0].code == "AF1003"


def test_always_event_and_case_nodes_are_preserved_in_syntax_ast():
    from amsforge.frontend.parser import parse_text

    source = (
        "module m; reg state; always @(posedge clk) begin "
        "case (state) 0: state = 1; default: state = 0; endcase end endmodule"
    )
    result = parse_text(source, "event_case.vams")

    assert result.module is not None
    process = result.module.processes[0]
    assert process.sensitivity[0].edge == "posedge"
    assert isinstance(process.statements[0], SyntaxCase)
    assert len(process.statements[0].items) == 2
    assert process.statements[0].items[0].labels is not None
    assert process.statements[0].items[1].labels is None


@pytest.mark.parametrize("edge", ["posedge", "negedge"])
def test_edge_trigger_is_typed_and_source_mapped(edge):
    from amsforge.frontend.analyzer import analyze_text

    source = f"module m; integer clk, q; always @({edge} clk) q=1; endmodule"
    result = analyze_text(source, "edge.vams")

    process = result.semantic_module.processes[0]
    assert process.support_status is SupportStatus.SUPPORTED
    assert process.trigger.symbol == "clk"
    trigger = source[process.trigger.span.start.offset:process.trigger.span.end.offset]
    assert trigger == f"{edge} clk"


@pytest.mark.parametrize(("sensitivity", "declaration", "body", "expected_span"), [
    ("@clk", "integer clk, q;", "q=1;", "clk"),
    ("@(posedge clk or negedge rst)", "integer clk, rst, q;", "q=1;", "posedge clk"),
    ("@(posedge clk)", "real clk; integer q;", "q=1;", "posedge clk"),
    ("@(posedge clk)", "integer clk, q;", "clk=1;", "posedge clk"),
    ("@(posedge clk)", "integer clk, q;", "@ (posedge q) q=1;", "@ (posedge q) q=1;"),
])
def test_ineligible_edge_controls_are_located(sensitivity, declaration, body, expected_span):
    from amsforge.frontend.analyzer import analyze_text

    source = f"module m; {declaration} always {sensitivity} {body} endmodule"
    result = analyze_text(source, "ineligible_edge.vams")

    assert result.semantic_module.processes[0].support_status in {
        SupportStatus.DEFERRED, SupportStatus.INVALID
    }
    assert any(source[item.span.start.offset:item.span.end.offset] == expected_span
               for item in result.diagnostics)


def test_case_retains_order_duplicate_defaults_and_null_bodies():
    from amsforge.frontend.parser import parse_text

    source = (
        "module m; integer x; initial case (x) default: ; "
        "1,2: x=1; default: x=0; endcase endmodule"
    )
    result = parse_text(source, "case.vams")

    assert result.module is not None
    case = result.module.processes[0].statements[0]
    assert [item.labels is None for item in case.items] == [True, False, True]
    assert [
        source[item.span.start.offset:item.span.end.offset].split(":")[0]
        for item in case.items
    ] == ["default", "1,2", "default"]
    assert case.items[0].statements == ()
    assert source[case.items[2].span.start.offset:case.items[2].span.end.offset].startswith("default")


def test_case_label_identifier_starting_with_default_is_not_a_default_item():
    from amsforge.frontend.parser import parse_text

    source = (
        "module m; parameter integer default_label=1; integer x,y; "
        "initial case (x) default_label: y=7; endcase endmodule"
    )
    result = parse_text(source, "default_label.vams")
    case = result.module.processes[0].statements[0]

    assert case.items[0].labels is not None
    assert case.items[0].labels[0].name == "default_label"


def test_analog_event_statement_retains_nested_cross_call_for_classification():
    from amsforge.frontend.parser import parse_text

    source = "module m; electrical a; analog begin @(cross(V(a), 0)) V(a) <+ 0; end endmodule"
    result = parse_text(source, "cross.vams")

    assert result.module is not None
    event = result.module.processes[0].statements[0]
    assert event.kind == "event_statement"
    nested_calls = event.children
    cross = next(child for child in nested_calls if child.kind == "call:cross")
    assert source[cross.span.start.offset:cross.span.end.offset] == "cross(V(a), 0)"
    assert any(child.kind == "call:V" for child in cross.children)


@pytest.mark.parametrize("operator", ["===", "!=="])
def test_parser_preserves_exact_case_equality_operator(operator):
    from amsforge.frontend.parser import parse_text

    result = parse_text(
        f"module m; electrical a, b, out; analog begin V(out) <+ a {operator} b; end endmodule",
        "case_equality.vams",
    )

    assert result.module is not None
    expression = result.module.processes[0].statements[0].value
    assert isinstance(expression, SyntaxBinary)
    assert expression.operator == operator

def test_delay_block_retains_all_children_and_control_span():
    from amsforge.frontend.parser import parse_text
    from amsforge.frontend.syntax import SyntaxDelay

    source = "module m; integer x, y; initial #2 begin x = 1; y = 2; end endmodule"
    result = parse_text(source, "delay.vams")
    delay = result.module.processes[0].statements[0]

    assert isinstance(delay, SyntaxDelay)
    assert delay.literal_ticks == 2
    assert [statement.target.name for statement in delay.statements] == ["x", "y"]
    assert source[delay.control_span.start.offset] == "#"


@pytest.mark.parametrize("expression,operator", [("a*b*c","*"),("a/b/c","/"),("a + b + c","+")])
def test_chained_arithmetic_retains_every_operand(expression,operator):
    from amsforge.frontend.parser import parse_text
    source=f"module m; real a,b,c,x; initial x={expression}; endmodule"
    result=parse_text(source,"chain.vams")
    assert result.diagnostics==()
    value=result.module.processes[0].statements[0].value
    assert isinstance(value,SyntaxBinary)
    assert value.operator==operator
    assert isinstance(value.left,SyntaxBinary)
    assert value.left.operator==operator
    assert [value.left.left.name,value.left.right.name,value.right.name]==['a','b','c']
