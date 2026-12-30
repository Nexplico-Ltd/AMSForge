# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import pytest
from pathlib import Path

from amsforge.frontend.analyzer import analyze_source, analyze_text
from amsforge.frontend.diagnostics import Diagnostic, DiagnosticCategory, Severity, SupportStatus
from amsforge.frontend.report import build_report
from amsforge.frontend.source import SourcePosition, SourceSpan
from amsforge.frontend.support import SupportDecision, classify_construct
from amsforge.frontend.syntax import SyntaxModule, SyntaxProcess

CORPUS = Path(__file__).parent / "corpus"


def test_initial_and_plain_always_are_supported_process_kinds():
    assert classify_construct("initial", context="process").status is SupportStatus.SUPPORTED
    decision = classify_construct("always", context="process")
    assert decision.status is SupportStatus.SUPPORTED
    assert decision.target_milestone is None


@pytest.mark.parametrize("body", [
    "#2 x=1;",
    "begin if (x) #2 x=1; else #3 x=2; end",
    "begin case (x) 1: #2 x=1; default: #3 x=2; endcase end",
    "begin if (x) x=1; #2 x=2; end",
    "begin case (x) 1: x=1; endcase #2 x=2; end",
])
def test_plain_always_is_supported_when_every_path_has_positive_delay(body):
    result = analyze_text(f"module m; integer x; always {body} endmodule", "always.vams")

    assert result.semantic_module.processes[0].kind == "always"
    assert result.semantic_module.processes[0].support_status is SupportStatus.SUPPORTED
    assert not result.diagnostics


@pytest.mark.parametrize("event, declaration, expected_status, diagnostic_text", [
    ("@x", "integer x;", SupportStatus.DEFERRED, "x"),
    ("@(posedge x)", "reg x;", SupportStatus.INVALID, "posedge x"),
])
def test_ineligible_sensitive_always_is_located_at_event_span(
    event, declaration, expected_status, diagnostic_text,
):
    source = f"module m; {declaration} always {event} #2 x=1; endmodule"
    result = analyze_text(source, "sensitive_always.vams")

    assert result.semantic_module.processes[0].support_status is expected_status
    assert any(
        diagnostic.support_status is expected_status
        and source[diagnostic.span.start.offset:diagnostic.span.end.offset] == diagnostic_text
        and source.index(event) <= diagnostic.span.start.offset
        and diagnostic.span.end.offset <= source.index(event) + len(event)
        for diagnostic in result.diagnostics
    )


@pytest.mark.parametrize("body", [
    "x=1;",
    "#0 x=1;",
    "if (1) #2 x=1;",
    "case (x) 1: #2 x=1; endcase",
])
def test_plain_always_rejects_a_path_without_positive_delay(body):
    source = f"module m; integer x; always {body} endmodule"
    result = analyze_text(source, "unguarded_always.vams")

    process = result.semantic_module.processes[0]
    assert process.support_status is SupportStatus.INVALID
    assert any(
        diagnostic.support_status is SupportStatus.INVALID
        and process.span.start.offset <= diagnostic.span.start.offset
        and diagnostic.span.end.offset <= process.span.end.offset
        for diagnostic in result.diagnostics
    )


def test_unsupported_always_child_retains_unsupported_status():
    result = analyze_text("module m; integer x; always x=timer(1); endmodule")

    assert result.semantic_module.processes[0].support_status is SupportStatus.UNSUPPORTED
    assert not any(item.code == "AF2008" for item in result.diagnostics)


def test_cross_is_deferred_to_v03():
    decision = classify_construct("cross", context="call")

    assert decision.status is SupportStatus.DEFERRED
    assert decision.target_milestone == "v0.3"


@pytest.mark.parametrize("name", ["laplace_nd", "laplace_np", "laplace_zd", "laplace_zp", "timer"])
def test_known_unsupported_calls_have_no_target_milestone(name):
    decision = classify_construct(name, context="call")

    assert decision.status is SupportStatus.UNSUPPORTED
    assert decision.target_milestone is None


def test_unknown_calls_are_unsupported_and_known_analog_calls_supported():
    assert classify_construct("my_helper", context="call").status is SupportStatus.UNSUPPORTED
    assert classify_construct("transition", context="call").status is SupportStatus.SUPPORTED


@pytest.mark.parametrize(
    "name",
    [
        "posedge",
        "negedge",
    ],
)
def test_edge_constructs_are_supported_only_in_event_process_context(name):
    event_decision = classify_construct(name, context="event_process")
    analog_decision = classify_construct(name, context="analog_process")

    assert event_decision.status is SupportStatus.SUPPORTED
    assert event_decision.target_milestone is None
    if name == "event_if":
        assert analog_decision.status is SupportStatus.SUPPORTED
    else:
        assert analog_decision.status is SupportStatus.UNSUPPORTED
    assert analog_decision.target_milestone is None


def test_only_blocking_assignment_is_supported_in_event_context():
    decision = classify_construct("blocking_assignment", context="event_process")
    assert decision.status is SupportStatus.SUPPORTED
    assert decision.target_milestone is None


def test_duplicate_case_default_is_located():
    source = (
        "module m; integer x; initial case (x) "
        "default: x=1; 1: x=2; default: x=3; endcase endmodule"
    )
    result = analyze_text(source, "default.vams")
    diagnostic = next(item for item in result.diagnostics if item.code == "AF2007")
    assert source[diagnostic.span.start.offset:diagnostic.span.end.offset].startswith("default")


def test_nonblocking_assignment_is_supported_only_in_event_context():
    event = classify_construct("nonblocking_assignment", context="event_process")
    analog = classify_construct("nonblocking_assignment", context="analog_process")

    assert event.status is SupportStatus.SUPPORTED
    assert event.target_milestone is None
    assert analog.status is SupportStatus.UNSUPPORTED


def test_event_process_and_statement_aggregate_unsupported_child_expression():
    result = analyze_text("module m; integer x; initial x=timer(1); endmodule", "child.vams")
    process = result.semantic_module.processes[0]
    assignment = process.statements[0]

    assert assignment.kind == "blocking_assignment"
    assert assignment.support_status is SupportStatus.UNSUPPORTED
    assert process.support_status is SupportStatus.UNSUPPORTED
    assert any(item.construct == "timer" and item.support_status is SupportStatus.UNSUPPORTED
               for item in result.diagnostics)


@pytest.mark.parametrize("operator", ["=", "<="])
def test_indexed_event_assignment_target_is_invalid_at_target_span(operator):
    source = f"module m; integer x; initial x[0] {operator} 1; endmodule"

    result = analyze_text(source, "indexed.vams")

    diagnostic = next(item for item in result.diagnostics if item.code == "AF2006")
    assert diagnostic.support_status is SupportStatus.INVALID
    assert source[diagnostic.span.start.offset:diagnostic.span.end.offset] == "x[0]"
    assert result.semantic_module.processes[0].statements[0].support_status is SupportStatus.INVALID


def test_support_decision_enforces_target_milestone_invariant():
    with pytest.raises(ValueError):
        SupportDecision(SupportStatus.DEFERRED)
    with pytest.raises(ValueError):
        SupportDecision(SupportStatus.SUPPORTED, "v0.2")
    with pytest.raises(ValueError):
        SupportDecision(SupportStatus.UNSUPPORTED, "v0.2")


def test_support_decision_rejects_string_status():
    with pytest.raises(TypeError, match="SupportStatus"):
        SupportDecision("deferred")


def test_unsupported_construct_context_is_not_implicitly_supported():
    assert classify_construct("custom_thing", context="call").status is SupportStatus.UNSUPPORTED


def test_supported_plus_deferred_source_is_deferred():
    result = analyze_text("module m; integer x; always @x #2 x=1; endmodule", "deferred_always.vams")

    deferred = [d for d in result.diagnostics if d.support_status is SupportStatus.DEFERRED]
    assert deferred[0].code == "AF3002"
    assert deferred[0].target_milestone == "v0.2"
    assert deferred[0].severity is Severity.WARNING
    assert result.semantic_module.support_status is SupportStatus.DEFERRED


def test_laplace_reports_explicit_unsupported_diagnostic():
    result = analyze_source(CORPUS / "unsupported_laplace.vams")

    diagnostic = next(d for d in result.diagnostics if d.code == "AF3003")
    assert diagnostic.support_status is SupportStatus.UNSUPPORTED
    assert diagnostic.construct == "laplace_nd"
    assert diagnostic.severity is Severity.ERROR
    assert result.semantic_module.support_status is SupportStatus.UNSUPPORTED


def test_concatenation_expression_is_source_located_and_unsupported_not_crash():
    source = "module m; real x; analog begin V(x) <+ {1, 2}; end endmodule"

    result = analyze_text(source, path="concat.vams")

    diagnostic = next(item for item in result.diagnostics if item.construct == "concatenation")
    assert diagnostic.code == "AF3003"
    assert diagnostic.support_status is SupportStatus.UNSUPPORTED
    assert source[diagnostic.span.start.offset:diagnostic.span.end.offset] == "{1, 2}"
    expression = next(item for item in result.semantic_ast.expressions if item.kind == "concatenation")
    assert expression.support_status is SupportStatus.UNSUPPORTED
    assert not any(item.code == "AF2003" and item.construct == "contribution value" for item in result.diagnostics)


def test_invalid_concatenation_child_keeps_parent_invalid_in_ast_and_report():
    source = "module m; electrical x; analog begin V(x) <+ {missing, 2}; end endmodule"

    result = analyze_text(source, path="invalid_concat_child.vams")

    child_error = next(item for item in result.diagnostics if item.code == "AF2002")
    assert child_error.support_status is SupportStatus.INVALID
    expression = next(item for item in result.semantic_ast.expressions if item.kind == "concatenation")
    assert expression.support_status is SupportStatus.INVALID
    assert any(
        item.code == "AF3003" and item.construct == "concatenation"
        and item.support_status is SupportStatus.UNSUPPORTED
        for item in result.diagnostics
    )
    assert not any(item.code == "AF2003" and item.construct == "contribution value" for item in result.diagnostics)

    report = build_report(result, "invalid_concat_child.vams")
    parent_entry = next(
        item for item in report.constructs
        if item["kind"] == "concatenation"
    )
    assert parent_entry["status"] == "invalid"


def test_event_operation_in_analog_process_reports_af4002_at_exact_span():
    source = "module m; real x; analog begin #1 x = 2; end endmodule"
    result = analyze_text(source, path="analog_delay.vams")

    diagnostic = next(d for d in result.diagnostics if d.code == "AF4002")
    assert diagnostic.support_status is SupportStatus.INVALID
    assert diagnostic.severity is Severity.ERROR
    assert source[diagnostic.span.start.offset:diagnostic.span.end.offset] == "#1 x = 2;"
    assert result.semantic_module.processes[0].support_status is SupportStatus.INVALID


def test_preserved_module_constructs_are_unsupported():
    source = "module m; function real f; endfunction endmodule"
    result = analyze_text(source)

    assert any(d.code == "AF3001" and d.construct == "function" for d in result.diagnostics)
    assert result.semantic_module.support_status is SupportStatus.UNSUPPORTED


def test_cross_call_is_deferred_with_exact_span():
    source = "module m; electrical a, b; analog begin V(b) <+ cross(V(a), 1); end endmodule"
    result = analyze_text(source)

    diagnostic = next(d for d in result.diagnostics if d.construct == "cross")
    assert diagnostic.code == "AF3002"
    assert diagnostic.target_milestone == "v0.3"
    assert source[diagnostic.span.start.offset:diagnostic.span.end.offset] == "cross(V(a), 1)"


def test_diagnostic_rejects_string_support_status():
    span = SourceSpan("x.vams", SourcePosition(0, 1, 1), SourcePosition(1, 1, 2))
    with pytest.raises(TypeError, match="SupportStatus"):
        Diagnostic("AF3002", Severity.WARNING, DiagnosticCategory.SUPPORT, "deferred", span, "initial", "deferred", "v0.2")


def test_voltage_access_requires_electrical_node():
    source = "module m; real x; electrical out; analog begin V(out) <+ V(x); end endmodule"
    result = analyze_text(source)

    diagnostic = next(d for d in result.diagnostics if d.code == "AF4001")
    assert diagnostic.support_status is SupportStatus.INVALID
    assert source[diagnostic.span.start.offset:diagnostic.span.end.offset] == "V(x)"


def test_array_declaration_is_recognized_but_unavailable():
    result = analyze_text("module m; real x[1:0]; endmodule")

    assert any(d.code == "AF3004" and d.support_status is SupportStatus.UNSUPPORTED for d in result.diagnostics)
    assert result.semantic_module.support_status is SupportStatus.UNSUPPORTED


def test_analog_cross_event_is_deferred_to_v03():
    source = (
        "module m; electrical a, b; analog begin "
        "@(cross(V(a) - 1, 1)) V(b) <+ 1; end endmodule"
    )
    result = analyze_text(source)

    assert result.semantic_module is not None
    assert result.semantic_module.support_status is SupportStatus.DEFERRED
    assert any(d.construct == "cross" and d.target_milestone == "v0.3" for d in result.diagnostics)
    assert not any(d.code == "AF3004" for d in result.diagnostics)


def test_unrecognized_process_kind_reports_af4003():
    from amsforge.frontend.analyzer import _analyze_module

    span = SourceSpan("unknown.vams", SourcePosition(0, 1, 1), SourcePosition(8, 1, 9))
    module = SyntaxModule("m", (), (), (SyntaxProcess("mystery", (), (), span),), span)
    result = _analyze_module(module)

    assert any(d.code == "AF4003" and d.support_status is SupportStatus.INVALID for d in result.diagnostics)
    assert result.semantic_module.support_status is SupportStatus.INVALID


@pytest.mark.parametrize(
    ("label", "source", "kind", "status", "milestone"),
    [
        ("module", "module m; endmodule", "module", "supported", None),
        ("ports/declarations/parameters", "module m(a); input real a; parameter real p=1; real x; endmodule", "declaration:real", "supported", None),
        ("electrical", "module m; electrical a; endmodule", "declaration:electrical", "supported", None),
        ("analog", "module m; analog begin end endmodule", "analog", "supported", None),
        ("V", "module m; electrical a; analog begin V(a) <+ 1; end endmodule", "call:v", "supported", None),
        ("selected I", "module m; electrical a; analog begin I(a) <+ 1; end endmodule", "call:i", "supported", None),
        ("contribution", "module m; electrical a; analog begin V(a) <+ 1; end endmodule", "contribution", "supported", None),
        ("transition", "module m; electrical a; analog begin V(a) <+ transition(1,0,1); end endmodule", "call:transition", "supported", None),
        ("analog if/else", "module m; electrical a; analog begin if (1) V(a) <+ 1; else V(a) <+ 0; end endmodule", "if", "supported", None),
        ("initial", "module m; integer x; initial x = 1; endmodule", "initial", "supported", None),
        ("always", "module m; integer x; always #2 x = 1; endmodule", "always", "supported", None),
        ("delay", "module m; integer x; initial #1 x = 1; endmodule", "delay", "supported", None),
        ("posedge", "module m; integer x, q; always @(posedge x) q <= 1; endmodule", "posedge", "supported", None),
        ("negedge", "module m; integer x, q; always @(negedge x) q <= 1; endmodule", "negedge", "supported", None),
        ("blocking assignment", "module m; integer x; initial x = 1; endmodule", "blocking_assignment", "supported", None),
        ("nonblocking assignment", "module m; integer x; initial x <= 1; endmodule", "nonblocking_assignment", "supported", None),
        ("event if", "module m; integer x; initial if (1) x = 1; endmodule", "if", "supported", None),
        ("simple case", "module m; integer x; initial case (x) 0: x=1; default: x=0; endcase endmodule", "case", "supported", None),
        ("cross", "module m; electrical a,b; analog begin V(b) <+ cross(V(a),1); end endmodule", "call:cross", "deferred", "v0.3"),
        ("timer", "module m; electrical a; analog begin V(a) <+ timer(1); end endmodule", "call:timer", "unsupported", None),
        ("laplace_nd", "module m; electrical a; analog begin V(a) <+ laplace_nd(1,{1},{1}); end endmodule", "call:laplace_nd", "unsupported", None),
        ("laplace_np", "module m; electrical a; analog begin V(a) <+ laplace_np(1,{1},{1}); end endmodule", "call:laplace_np", "unsupported", None),
        ("laplace_zd", "module m; electrical a; analog begin V(a) <+ laplace_zd(1,{1},{1}); end endmodule", "call:laplace_zd", "unsupported", None),
        ("laplace_zp", "module m; electrical a; analog begin V(a) <+ laplace_zp(1,{1},{1}); end endmodule", "call:laplace_zp", "unsupported", None),
    ],
)
def test_recognition_matrix_constructs_are_source_analyzed(label, source, kind, status, milestone):
    result = analyze_text(source, path=f"{label.replace('/', '_')}.vams")
    assert result.semantic_module is not None, label

    matches = [item for item in result.classified_constructs if item.kind == kind]
    matches += [item for item in result.semantic_ast.expressions if item.kind.lower() == kind.lower()] if result.semantic_ast else []
    matches += [item for item in result.semantic_module.processes if item.kind == kind]
    matches += [item for process in result.semantic_module.processes for item in process.statements if item.kind == kind]
    matches += [item for item in result.semantic_module.declarations if item.kind == kind]
    matches += [item for item in result.diagnostics if item.construct == kind]
    if kind == "module":
        assert result.semantic_module.support_status.value == status
        return
    if label == "ports/declarations/parameters":
        assert {symbol.name for symbol in result.semantic_ast.symbols} >= {"a", "p", "x"}
    assert matches, f"{label}: construct {kind} not inventoried"
    assert any(item.support_status.value == status for item in matches), label
    if milestone:
        assert any(item.target_milestone == milestone for item in matches), label

@pytest.mark.parametrize("delay", ["-1", "1.5", "P", "(P + 1)", "(3)", "+3"])
def test_event_delay_requires_a_bare_nonnegative_decimal_integer(delay):
    source = f"module m; integer x; parameter integer P=3; initial #{delay} x = 1; endmodule"
    result = analyze_text(source, path="bad_delay.vams")
    diagnostic = next(item for item in result.diagnostics if item.construct == "delay")

    assert diagnostic.support_status is SupportStatus.INVALID
    assert source[diagnostic.span.start.offset] == "#"


def test_delay_analysis_retains_nested_statements_in_source_order():
    source = (
        "module m; integer x, y, z; initial begin "
        "#2 begin x = 1; y = 2; end #3 z = 3; end endmodule"
    )
    result = analyze_text(source, path="nested_delay.vams")
    statements = result.semantic_module.processes[0].statements

    assert [item.kind for item in statements] == ["delay", "blocking_assignment", "blocking_assignment", "delay", "blocking_assignment"]

def test_delay_body_retains_nested_delay_and_supported_assignment():
    from amsforge.frontend.parser import parse_text
    from amsforge.frontend.syntax import SyntaxDelay

    source = "module m; integer x, y; initial #2 begin x = 1; #3 y = 2; end endmodule"
    parsed = parse_text(source, "nested_delay.vams")
    outer = parsed.module.processes[0].statements[0]
    assert isinstance(outer, SyntaxDelay)
    assert isinstance(outer.statements[1], SyntaxDelay)
    assert outer.statements[1].literal_ticks == 3

    deferred_source = "module m; integer x; initial #2 begin x <= 1; end endmodule"
    result = analyze_text(deferred_source, path="deferred_delay.vams")
    assignment = next(item for item in result.semantic_module.processes[0].statements if item.kind == "nonblocking_assignment")
    assert assignment.kind == "nonblocking_assignment"
    assert assignment.support_status is SupportStatus.SUPPORTED


def test_empty_delay_body_is_invalid():
    source = "module m; integer x; initial begin #1 begin end x = 1; end endmodule"
    result = analyze_text(source, path="empty_delay.vams")
    delays = [item for item in result.diagnostics if item.construct == "delay"]
    assert [item.support_status for item in delays] == [SupportStatus.INVALID]


@pytest.mark.parametrize(
    ("label", "source", "construct"),
    [
        ("user function", "module m; function real f(input real x); f=x; endfunction endmodule", "function"),
        ("user task", "module m; task t; endtask endmodule", "task"),
        ("discipline", "module m; discipline electrical_d; potential: V; flow: I; enddiscipline endmodule", "discipline"),
        ("nature", "module m; nature voltage_n; units=\"V\"; access=V; endnature endmodule", "nature"),
        ("connectmodule", "module m; connectmodule bridge; endconnectmodule endmodule", "connectmodule"),
        ("multidimensional", "module m; real matrix[1:0][1:0]; endmodule", "array declaration"),
        ("complex", "module m; complex real z; endmodule", "complex"),
        ("SystemVerilog class", "module m; class C; endclass endmodule", "class"),
        ("SystemVerilog interface", "module m; interface I; endinterface endmodule", "interface"),
        ("A2D recognizable", "module m; electrical a; always @(cross(V(a) - 1, 1)) q=1; endmodule", "cross"),
        ("D2A recognizable", "module m; electrical a; reg q; analog begin V(a) <+ transition(q,0,1); end endmodule", "call:transition"),
    ],
)
def test_preflight_addendum_constructs_are_never_silently_lost(label, source, construct):
    from amsforge.frontend.parser import parse_text

    parsed = parse_text(source, path=f"{label.replace(' ', '_')}.vams")
    assert parsed.module is not None, f"{label}: parser failed: {parsed.diagnostics}"
    analysis = analyze_text(source, path=f"{label.replace(' ', '_')}.vams")
    retained = [item.kind for item in analysis.classified_constructs]
    retained.extend(item.kind.lower() for item in analysis.semantic_ast.expressions) if analysis.semantic_ast else None
    retained.extend(item.kind for item in analysis.semantic_module.declarations) if analysis.semantic_module else None
    if construct == "array declaration":
        assert any(item.code == "AF3004" for item in analysis.diagnostics)
    else:
        assert any(construct in item for item in retained), f"{label}: {retained}"
    if label in {"user function", "user task", "discipline", "nature", "connectmodule", "complex", "SystemVerilog class", "SystemVerilog interface"}:
        assert analysis.semantic_module.support_status in {SupportStatus.UNSUPPORTED, SupportStatus.INVALID}


@pytest.mark.parametrize(("body", "construct"), [
    ("case (c) i[0]: n = 1; endcase", "indexed reference"),
    ("case (c) {i, c}: n = 1; endcase", "concatenation"),
    ("case (c) 0: n = 1; 1, i[0]: n = 2; default: n = 3; endcase", "indexed reference"),
    ("if (c) case (c) i[0]: n = 1; endcase", "indexed reference"),
])
def test_unsupported_case_label_makes_the_module_unsupported(body, construct):
    result = analyze_text(f"module m; integer c, i, n; initial {body} endmodule")
    assert [item.construct for item in result.diagnostics] == [construct]
    process = result.semantic_module.processes[0]
    assert process.statements[0].support_status is SupportStatus.UNSUPPORTED
    assert process.support_status is SupportStatus.UNSUPPORTED
    assert result.semantic_module.support_status is SupportStatus.UNSUPPORTED


def test_supported_case_labels_keep_the_module_supported():
    result = analyze_text(
        "module m; integer c, i, n; initial case (c) 0, i: n = 1; default: n = 2; endcase endmodule"
    )
    assert not result.diagnostics
    assert result.semantic_module.support_status is SupportStatus.SUPPORTED
