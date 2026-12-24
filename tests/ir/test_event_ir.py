# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import hashlib
import json
from dataclasses import replace

import pytest

from amsforge.frontend.analyzer import analyze_text
from amsforge.frontend.semantic import Domain, ValueType
from amsforge.frontend.source import SourcePosition, SourceSpan
from amsforge.ir import IRBuildError, build_event_ir
from amsforge.ir.codec import parse_ir_json, render_ir_json
from amsforge.ir.model import (
    IRBlockingAssignment, IRDeclaration, IRDelay, IREventCase, IREventCaseItem,
    IREventIf, IREventProcess, IREventTrigger, IRExpr, IRModule, IRNonblockingAssignment,
)
from amsforge.ir.validate import IRValidationError, validate_ir


def test_build_event_ir_maps_typed_initial_assignments_in_source_order():
    from amsforge.ir.model import IRBlockingAssignment, IREventProcess

    source = "parameter integer P = 2; integer x; initial begin x = P; x = x + 1; end"
    result = analyze_text("module m; " + source + " endmodule", "event.vams")
    module = build_event_ir(result)
    rendered = render_ir_json(module)

    assert module.schema_version == "1.2"
    assert [item.kind for item in module.event_processes] == ["initial"]
    assignments = module.event_processes[0].statements
    assert len(assignments) == 2
    assert all(isinstance(item, IRBlockingAssignment) for item in assignments)
    assert isinstance(module.event_processes[0], IREventProcess)
    assert [item.id for item in module.declarations] == ["d0", "d1"]
    assert module.event_processes[0].id == "p0"
    assert [item.id for item in assignments] == ["s0", "s1"]
    full_source = "module m; " + source + " endmodule"
    assert assignments[0].target.span.start.offset == full_source.index("x = P")
    assert assignments[0].value.span.start.offset == full_source.index("P", full_source.index("x = P"))
    assert assignments[0].target.symbol == "x"
    assert assignments[0].value.symbol == "P"
    assert assignments[1].target.span.start.offset < assignments[1].value.span.start.offset
    assert rendered == render_ir_json(build_event_ir(analyze_text("module m; " + source + " endmodule", "event.vams")))


def test_schema_15_accepts_nested_assignment_and_rejects_it_in_14(event_module):
    assignment = event_module.event_processes[0].statements[0]
    condition = IRExpr("e_cond", "literal", ValueType.INTEGER, assignment.span, literal_value=1)
    branch = IREventIf("s_if", condition, (assignment,), (), assignment.span)
    process = replace(event_module.event_processes[0], statements=(branch,))
    module = replace(event_module, schema_version="1.5", event_processes=(process,))
    assert validate_ir(module) is None
    with pytest.raises(IRValidationError):
        validate_ir(replace(module, schema_version="1.4"))


def test_event_builder_maps_case_items_without_flattening():
    source = "module m; integer x; initial case (x) 0: x=1; default: x=2; endcase endmodule"
    module = build_event_ir(analyze_text(source, "case.vams"))
    assert module.schema_version == "1.5"
    case = module.event_processes[0].statements[0]
    assert isinstance(case, IREventCase)
    assert [item.labels is None for item in case.items] == [False, True]
    assert case.selector.symbol == "x"
    assert case.items[0].labels[0].literal_value == 0


def test_event_builder_maps_nested_if_case_delay_and_nba_in_source_order():
    source = (
        "module m; integer x; initial begin x=0; if (x) begin "
        "case (x) 1: begin #0 x<=2; end default: x=3; endcase "
        "end else x<=4; end endmodule"
    )
    module = build_event_ir(analyze_text(source, "nested.vams"))
    outer_if = module.event_processes[0].statements[1]
    assert module.schema_version == "1.5"
    assert isinstance(outer_if, IREventIf)
    assert isinstance(outer_if.then_statements[0], IREventCase)
    case = outer_if.then_statements[0]
    assert isinstance(case.items[0].statements[0], IRDelay)
    assert case.items[0].statements[1].span.start.offset < case.items[1].span.start.offset
    statement_ids = [
        node.id for node in __import__("amsforge.ir.build_event", fromlist=["_walk_event_statements"])
        ._walk_event_statements(module.event_processes[0].statements)
    ]
    assert len(statement_ids) == len(set(statement_ids))
    assert outer_if.span.start.offset < case.span.start.offset


def test_event_builder_keeps_14_without_conditionals_byte_stable():
    source = "module m; integer x; initial begin x = 0; x <= x + 1; end endmodule"
    first = build_event_ir(analyze_text(source, "nba.vams"))
    second = build_event_ir(analyze_text(source, "nba.vams"))
    assert first.schema_version == "1.4"
    assert render_ir_json(first).encode() == render_ir_json(second).encode()


def test_event_builder_maps_plain_always_with_delays_and_stable_bytes():
    source = "module m; integer x; always begin #2 x=1; #3 x=2; end endmodule"
    first = build_event_ir(analyze_text(source, "always.vams"))
    second = build_event_ir(analyze_text(source, "always.vams"))

    assert first.schema_version == "1.6"
    assert [process.kind for process in first.event_processes] == ["always"]
    delays = [
        node for node in first.event_processes[0].statements
        if isinstance(node, IRDelay)
    ]
    assert [node.ticks for node in delays] == [2, 3]
    assert [
        source[node.span.start.offset:node.span.end.offset] for node in delays
    ] == ["#2", "#3"]
    assert render_ir_json(first).encode() == render_ir_json(second).encode()


def test_event_builder_preserves_initial_and_always_source_order():
    source = (
        "module m; integer x,y; initial begin #1 x=1; end "
        "always begin #2 y=2; end endmodule"
    )
    module = build_event_ir(analyze_text(source, "mixed_processes.vams"))

    assert module.schema_version == "1.6"
    assert [process.kind for process in module.event_processes] == ["initial", "always"]
    assert [process.span.start.offset for process in module.event_processes] == sorted(
        process.span.start.offset for process in module.event_processes
    )


def test_builder_maps_edge_trigger_to_schema_17():
    source = (
        "module m; integer clk,q; initial begin clk=0; #1 clk=1; end "
        "always @(posedge clk) q=1; endmodule"
    )

    first = build_event_ir(analyze_text(source, "edge.vams"))
    second = build_event_ir(analyze_text(source, "edge.vams"))
    triggered = first.event_processes[1].trigger

    assert first.schema_version == "1.7"
    assert [item.id for item in first.declarations] == ["d0", "d1"]
    assert [item.id for item in first.event_processes] == ["p0", "p1"]
    assert first.event_processes[0].trigger is None
    assert isinstance(triggered, IREventTrigger)
    assert (triggered.edge, triggered.symbol) == ("posedge", "clk")
    assert source[triggered.span.start.offset:triggered.span.end.offset] == "posedge clk"
    assert render_ir_json(first).encode() == render_ir_json(second).encode()


def test_schema_17_keeps_triggerless_always_and_positive_delay():
    source = (
        "module m; integer clk,q,r; initial clk=0; "
        "always @(posedge clk) q=1; always begin #2 r=2; end endmodule"
    )

    module = build_event_ir(analyze_text(source, "mixed_edge.vams"))

    assert module.schema_version == "1.7"
    assert [process.trigger is None for process in module.event_processes] == [True, False, True]
    assert isinstance(module.event_processes[1].trigger, IREventTrigger)
    assert any(isinstance(node, IRDelay) for node in module.event_processes[2].statements)
    assert validate_ir(module) is None


def test_event_builder_keeps_legacy_schema_bytes_without_edge_controls():
    sources = (
        (
            "module m; integer x; initial x=1; endmodule",
            "1.2",
            "422f3330b7b92118c16df1eeefe0c8f1d781934b5a3765d6c32f33eaf1880f08",
        ),
        (
            "module m; integer x; always begin #2 x=1; end endmodule",
            "1.6",
            "ebd35a5d9e2a1641779ab06e46b3b133a6b2ac8f3114367461ccda31c1f3c335",
        ),
    )
    for source, version, baseline_sha256 in sources:
        first = build_event_ir(analyze_text(source, "legacy.vams"))
        second = build_event_ir(analyze_text(source, "legacy.vams"))
        assert first.schema_version == version
        rendered = render_ir_json(first).encode("utf-8")
        assert b'"trigger"' not in rendered
        assert rendered == render_ir_json(second).encode("utf-8")
        assert hashlib.sha256(rendered).hexdigest() == baseline_sha256


def test_event_builder_rejects_unsupported_sensitivity_with_location():
    source = "module m; integer clk,q; always @(clk) q=1; endmodule"

    with pytest.raises(IRBuildError) as caught:
        build_event_ir(analyze_text(source, "sensitivity.vams"))

    assert caught.value.diagnostic.span.start.offset == source.index("always")


def test_event_builder_rejects_second_edge_process_writer_with_location():
    source = (
        "module m; integer clk,q; initial clk=0; "
        "always @(posedge clk) q=1; always @(negedge clk) q=2; endmodule"
    )

    with pytest.raises(IRBuildError) as caught:
        build_event_ir(analyze_text(source, "multiple_writers.vams"))

    span = caught.value.diagnostic.span
    assert span.start.offset >= source.index("always @(negedge")
    assert source[span.start.offset:span.end.offset] == "q"
    assert span.end.offset <= len(source)


@pytest.mark.parametrize(
    "body, expected_version",
    [
        ("initial x = 1;", "1.2"),
        ("initial begin #1 x = 1; end", "1.3"),
        ("initial begin x <= 1; end", "1.4"),
        ("initial if (1) x = 1;", "1.5"),
    ],
)
def test_event_builder_retains_legacy_initial_schema_selection(body, expected_version):
    source = f"module m; integer x; {body} endmodule"

    module = build_event_ir(analyze_text(source, "initial.vams"))

    assert module.schema_version == expected_version
    assert [process.kind for process in module.event_processes] == ["initial"]


def test_event_builder_reports_later_always_reference_in_process_conflict():
    source = (
        "module m; integer x,y; initial x=1; "
        "always begin #2 y=x; end endmodule"
    )

    with pytest.raises(IRBuildError) as caught:
        build_event_ir(analyze_text(source, "conflict.vams"))

    span = caught.value.diagnostic.span
    assert span.start.offset == source.rindex("x")
    assert source[span.start.offset:span.end.offset] == "x"


def test_event_builder_rejects_variable_case_label_at_reference():
    source = "module m; integer x,y; initial case (x) y: x=1; endcase endmodule"
    with pytest.raises(IRBuildError) as caught:
        build_event_ir(analyze_text(source, "variable_label.vams"))
    span = caught.value.diagnostic.span
    assert source[span.start.offset:span.end.offset] == "y"


def test_schema_15_rejects_variable_case_labels(event_module):
    span = event_module.span
    assignment = event_module.event_processes[0].statements[0]
    selector = IRExpr("e3", "reference", ValueType.INTEGER, span, symbol="x")
    variable_label = IRExpr("e4", "reference", ValueType.INTEGER, span, symbol="x")
    item = IREventCaseItem("s_item", (variable_label,), (assignment,), span)
    case = IREventCase("s_case", selector, (item,), span)
    process = replace(event_module.event_processes[0], statements=(case,))
    with pytest.raises(IRValidationError, match="parameters only"):
        validate_ir(replace(event_module, schema_version="1.5", event_processes=(process,)))


def test_schema_15_conflict_analysis_includes_unselected_branch_reads(event_module):
    span = event_module.span
    first_assignment = event_module.event_processes[0].statements[0]
    condition = IRExpr("e3", "reference", ValueType.INTEGER, span, symbol="y")
    branch = IREventIf("s_if", condition, (first_assignment,), (), span)
    first = replace(event_module.event_processes[0], statements=(branch,))
    second_target = IRExpr("e4", "reference", ValueType.INTEGER, span, symbol="y")
    second_value = IRExpr("e5", "literal", ValueType.INTEGER, span, literal_value=1)
    second_assignment = IRBlockingAssignment("s1", second_target, second_value, span)
    second_variable = replace(event_module.declarations[0], id="d3", name="y")
    second = IREventProcess("p1", "initial", (second_assignment,), span)
    module = replace(
        event_module,
        schema_version="1.5",
        declarations=(*event_module.declarations, second_variable),
        event_processes=(first, second),
    )
    with pytest.raises(IRValidationError, match="process-order conflict"):
        validate_ir(module)


def test_schema_15_rejects_duplicate_nested_node_ids(event_module):
    assignment = event_module.event_processes[0].statements[0]
    condition = IRExpr("e3", "literal", ValueType.INTEGER, assignment.span, literal_value=1)
    branch = IREventIf(assignment.id, condition, (assignment,), (), assignment.span)
    process = replace(event_module.event_processes[0], statements=(branch,))
    with pytest.raises(IRValidationError, match="duplicate node id"):
        validate_ir(replace(event_module, schema_version="1.5", event_processes=(process,)))


def test_schema_15_nested_codec_round_trip(event_module):
    assignment = event_module.event_processes[0].statements[0]
    span = assignment.span
    condition = IRExpr("e3", "literal", ValueType.INTEGER, span, literal_value=1)
    selector = IRExpr("e4", "reference", ValueType.INTEGER, span, symbol="x")
    label = IRExpr("e5", "reference", ValueType.INTEGER, span, symbol="limit")
    delay = IRDelay("s2", 0, span)
    item = IREventCaseItem("s_case_item", (label,), (assignment, delay), span)
    default = IREventCaseItem("s_default", None, (), span)
    case = IREventCase("s_case", selector, (item, default), span)
    branch = IREventIf("s_if", condition, (case,), (), span)
    process = replace(event_module.event_processes[0], statements=(branch,))
    module = replace(event_module, schema_version="1.5", event_processes=(process,))
    encoded = render_ir_json(module)
    assert render_ir_json(parse_ir_json(encoded)) == encoded


@pytest.mark.parametrize("kind", ["if", "case"])
def test_legacy_schema_rejects_conditional_kind(event_module, kind):
    data = json.loads(render_ir_json(event_module))
    data["schema_version"] = "1.4"
    data["event_processes"][0]["statements"][0]["kind"] = kind
    with pytest.raises(IRValidationError):
        parse_ir_json(json.dumps(data))


@pytest.mark.parametrize("target, field", [
    (("if",), "condition"),
    (("case",), "selector"),
    (("case", "item"), "labels"),
])
def test_schema_15_codec_rejects_missing_nested_fields(event_module, target, field):
    assignment = event_module.event_processes[0].statements[0]
    span = assignment.span
    condition = IRExpr("e3", "literal", ValueType.INTEGER, span, literal_value=1)
    selector = IRExpr("e4", "reference", ValueType.INTEGER, span, symbol="x")
    label = IRExpr("e5", "reference", ValueType.INTEGER, span, symbol="limit")
    case = IREventCase("s_case", selector, (
        IREventCaseItem("s_item", (label,), (assignment,), span),
        IREventCaseItem("s_default", None, (), span),
    ), span)
    branch = IREventIf("s_if", condition, (case,), (), span)
    process = replace(event_module.event_processes[0], statements=(branch,))
    encoded = json.loads(render_ir_json(replace(
        event_module, schema_version="1.5", event_processes=(process,),
    )))
    node = encoded["event_processes"][0]["statements"][0]
    if target[0] == "case":
        node = node["then_statements"][0]
    if len(target) == 2:
        node = node["items"][0]
    del node[field]
    with pytest.raises(IRValidationError):
        parse_ir_json(json.dumps(encoded))


@pytest.mark.parametrize("source, expected_span_text", [
    ("always x = 1;", "always"),
    ("reg x; initial x = 1;", "x"),
    ("logic x; initial x = 1;", "x"),
    ("wire x; initial x = 1;", "x"),
    ("electrical x; initial x = 1;", "x"),
    ("analog begin V(a) <+ 1; end", "analog"),
    ("module_port", "x"),
    ("integer x = 1; initial x = 2;", "x = 1"),
])
def test_build_event_ir_rejects_ineligible_sources_at_construct(source, expected_span_text):
    if source == "module_port":
        text = "module m(x); input integer x; initial x = 1; endmodule"
    else:
        declarations = "integer x; electrical a;" if "electrical" not in source else "integer x;"
        text = f"module m; {declarations} {source} endmodule"
    result = analyze_text(text, "ineligible.vams")

    with pytest.raises(IRBuildError) as caught:
        build_event_ir(result)
    diagnostic = caught.value.diagnostic
    assert diagnostic.code.startswith("AF5")
    located = text[diagnostic.span.start.offset:diagnostic.span.end.offset]
    assert located
    assert expected_span_text.lower() in located.lower()


def test_build_event_ir_rejects_unmapped_deferred_construct_inventory():
    from dataclasses import replace
    from amsforge.frontend.analyzer import ClassifiedConstruct
    from amsforge.frontend.diagnostics import SupportStatus

    result = analyze_text("module m; integer x; initial x = 1; endmodule", "deferred.vams")
    span = result.semantic_module.processes[0].span
    hidden = ClassifiedConstruct("always", span, SupportStatus.DEFERRED, "v0.2")
    tampered = replace(result, classified_constructs=(*result.classified_constructs, hidden))

    with pytest.raises(IRBuildError) as caught:
        build_event_ir(tampered)
    assert caught.value.diagnostic.code.startswith("AF5")


@pytest.mark.parametrize("declaration, fragment", [
    ("parameter integer P;", "P"),
    ("parameter integer P = 4 / 2;", "/"),
    ("parameter integer P = 1 ? 2 : 3;", "?"),
])
def test_event_builder_rejects_invalid_parameter_initializer(declaration, fragment):
    source = f"module m; {declaration} integer x; initial x = P; endmodule"
    with pytest.raises(IRBuildError) as caught:
        build_event_ir(analyze_text(source, "parameter.vams"))
    diagnostic = caught.value.diagnostic
    assert diagnostic.code.startswith("AF5")
    assert fragment in source[diagnostic.span.start.offset:diagnostic.span.end.offset]


def test_event_builder_rejects_malformed_analysis_result_with_diagnostic():
    from amsforge.frontend.analyzer import AnalysisResult

    with pytest.raises(IRBuildError) as caught:
        build_event_ir(AnalysisResult(None, ()))
    assert caught.value.diagnostic.code.startswith("AF5")
    assert caught.value.diagnostic.span.path == "<analysis>"


@pytest.fixture
def event_module(sample_ir):
    span = sample_ir.span
    variable = IRDeclaration("d1", "x", "variable", ValueType.INTEGER, Domain.NONE, span)
    parameter = IRDeclaration(
        "d2", "limit", "parameter", ValueType.INTEGER, Domain.NONE, span,
        IRExpr("e0", "literal", ValueType.INTEGER, span, literal_value=3),
    )
    target = IRExpr("e1", "reference", ValueType.INTEGER, span, symbol="x")
    value = IRExpr("e2", "reference", ValueType.INTEGER, span, symbol="limit")
    assignment = IRBlockingAssignment("s0", target, value, span)
    process = IREventProcess("p0", "initial", (assignment,), span)
    return IRModule("1.2", "events", (), (variable, parameter), (), span, (process,))


def _always_module(event_module, statements):
    process = replace(event_module.event_processes[0], kind="always", statements=statements)
    return replace(event_module, schema_version="1.6", event_processes=(process,))


def test_schema_16_always_round_trips_with_exact_process_fields(event_module):
    assignment = event_module.event_processes[0].statements[0]
    module = _always_module(event_module, (IRDelay("s_delay", 2, assignment.span), assignment))

    assert validate_ir(module) is None
    rendered = render_ir_json(module)
    data = json.loads(rendered)
    assert data["schema_version"] == "1.6"
    assert set(data) == {"schema_version", "name", "ports", "declarations", "analog_processes", "event_processes", "span"}
    assert set(data["event_processes"][0]) == {"id", "kind", "statements", "span"}
    assert data["event_processes"][0]["kind"] == "always"
    assert data["event_processes"][0]["statements"][0]["ticks"] == 2
    assert parse_ir_json(rendered) == module
    assert render_ir_json(parse_ir_json(rendered)) == rendered

    with pytest.raises(IRValidationError, match="unsupported event process kind"):
        validate_ir(replace(module, schema_version="1.5"))


def test_schema_16_always_rejects_zero_delay(event_module):
    assignment = event_module.event_processes[0].statements[0]
    module = _always_module(event_module, (IRDelay("s_delay", 0, assignment.span), assignment))
    with pytest.raises(IRValidationError, match="path without a positive delay"):
        validate_ir(module)


def test_schema_16_always_requires_delay_in_both_if_paths(event_module):
    assignment = event_module.event_processes[0].statements[0]
    span = assignment.span
    condition = IRExpr("e_cond", "literal", ValueType.INTEGER, span, literal_value=1)
    branch = IREventIf("s_if", condition, (IRDelay("s_delay", 1, span),), (), span)
    module = _always_module(event_module, (branch, assignment))
    with pytest.raises(IRValidationError, match="path without a positive delay"):
        validate_ir(module)


def test_schema_16_always_requires_case_default_or_later_delay(event_module):
    assignment = event_module.event_processes[0].statements[0]
    span = assignment.span
    selector = IRExpr("e_sel", "reference", ValueType.INTEGER, span, symbol="x")
    label = IRExpr("e_label", "literal", ValueType.INTEGER, span, literal_value=1)
    item = IREventCaseItem("s_item", (label,), (IRDelay("s_delay", 1, span),), span)
    case = IREventCase("s_case", selector, (item,), span)
    module = _always_module(event_module, (case, assignment))
    with pytest.raises(IRValidationError, match="path without a positive delay"):
        validate_ir(module)


def test_schema_16_always_accepts_delayed_nested_paths(event_module):
    assignment = event_module.event_processes[0].statements[0]
    span = assignment.span
    condition = IRExpr("e_cond", "literal", ValueType.INTEGER, span, literal_value=1)
    branch = IREventIf("s_if", condition, (IRDelay("s_then", 2, span),),
                       (IRDelay("s_else", 1, span),), span)
    module = _always_module(event_module, (branch, assignment))
    assert parse_ir_json(render_ir_json(module)) == module


def test_schema_16_initial_retains_nba_and_conditionals(event_module):
    assignment = event_module.event_processes[0].statements[0]
    span = assignment.span
    nba = IRNonblockingAssignment("s_nba", assignment.target, assignment.value, span)
    condition = IRExpr("e_cond", "literal", ValueType.INTEGER, span, literal_value=1)
    branch = IREventIf("s_if", condition, (nba,), (), span)
    module = replace(event_module, schema_version="1.6", event_processes=(
        replace(event_module.event_processes[0], statements=(branch,)),
    ))
    assert parse_ir_json(render_ir_json(module)) == module


def test_schema_16_codec_rejects_extra_process_field(event_module):
    assignment = event_module.event_processes[0].statements[0]
    module = _always_module(event_module, (IRDelay("s_delay", 2, assignment.span), assignment))
    data = json.loads(render_ir_json(module))
    data["event_processes"][0]["sensitivity"] = "*"
    with pytest.raises(IRValidationError, match="invalid event process fields"):
        parse_ir_json(json.dumps(data))


def _schema_17_module(event_module, always_trigger=True, always_kind="always"):
    span = event_module.span
    y = IRDeclaration("d3", "y", "variable", ValueType.INTEGER, Domain.NONE, span)
    initial = event_module.event_processes[0]
    initial = replace(initial, statements=(replace(
        initial.statements[0], value=IRExpr("e3", "literal", ValueType.INTEGER,
                                             span, literal_value=0),
    ),))
    target = IRExpr("e4", "reference", ValueType.INTEGER, span, symbol="y")
    value = IRExpr("e5", "reference", ValueType.INTEGER, span, symbol="x")
    assignment = IRBlockingAssignment("s1", target, value, span)
    delayed = IRDelay("s_delay", 1, span)
    trigger = None
    if always_trigger:
        trigger = IREventTrigger("posedge", "x", span)
    always = IREventProcess("p1", always_kind, (delayed, assignment), span, trigger)
    return replace(event_module, schema_version="1.7",
                   declarations=(*event_module.declarations, y),
                   event_processes=(initial, always))


def test_schema_17_trigger_round_trip(event_module):
    module = _schema_17_module(event_module)
    rendered = render_ir_json(module)
    data = json.loads(rendered)

    assert parse_ir_json(rendered) == module
    assert all(set(item) == {"id", "kind", "statements", "span", "trigger"}
               for item in data["event_processes"])
    assert data["event_processes"][0]["trigger"] is None
    assert data["event_processes"][1]["trigger"] == {
        "edge": "posedge", "symbol": "x", "span": data["span"],
    }
    assignment = module.event_processes[1].statements[1]
    nested = replace(module.event_processes[1], statements=(
        module.event_processes[1].statements[0],
        IREventIf("s_nested", IRExpr("e_nested", "literal", ValueType.INTEGER,
                                      module.span, literal_value=1),
                  (assignment,), (), module.span),
    ))
    nested_module = replace(module, event_processes=(module.event_processes[0], nested))
    assert parse_ir_json(render_ir_json(nested_module)) == nested_module
    plain = _schema_17_module(event_module, always_trigger=False)
    assert json.loads(render_ir_json(plain))["event_processes"][1]["trigger"] is None
    assert "trigger" not in json.loads(render_ir_json(event_module))["event_processes"][0]


def test_schema_17_rejects_invalid_trigger_or_writer(event_module):
    module = _schema_17_module(event_module)
    encoded = json.loads(render_ir_json(module))
    for mutation in (
        lambda process: process.pop("trigger"),
        lambda process: process.update(extra=None),
    ):
        data = json.loads(json.dumps(encoded))
        mutation(data["event_processes"][1])
        with pytest.raises(IRValidationError):
            parse_ir_json(json.dumps(data))
    for mutation in (
        lambda trigger: trigger.pop("span"),
        lambda trigger: trigger.update(extra=None),
    ):
        data = json.loads(json.dumps(encoded))
        mutation(data["event_processes"][1]["trigger"])
        with pytest.raises(IRValidationError):
            parse_ir_json(json.dumps(data))

    initial_with_trigger = replace(module.event_processes[0], trigger=module.event_processes[1].trigger)
    with pytest.raises(IRValidationError, match="only valid on always"):
        validate_ir(replace(module, event_processes=(initial_with_trigger, module.event_processes[1])))

    bad_edge = replace(module.event_processes[1], trigger=replace(
        module.event_processes[1].trigger, edge="both"))
    with pytest.raises(IRValidationError, match="edge"):
        validate_ir(replace(module, event_processes=(module.event_processes[0], bad_edge)))
    negative_edge = replace(module.event_processes[1], trigger=replace(
        module.event_processes[1].trigger, edge="negedge"))
    assert validate_ir(replace(module, event_processes=(module.event_processes[0], negative_edge))) is None
    unknown_symbol = replace(module.event_processes[1], trigger=replace(
        module.event_processes[1].trigger, symbol="missing"))
    with pytest.raises(IRValidationError, match="unknown"):
        validate_ir(replace(module, event_processes=(module.event_processes[0], unknown_symbol)))
    real_x = replace(module.declarations[0], value_type=ValueType.REAL)
    initial_real_target = replace(module.event_processes[0].statements[0], target=replace(
        module.event_processes[0].statements[0].target, value_type=ValueType.REAL))
    initial_real = replace(module.event_processes[0], statements=(initial_real_target,))
    with pytest.raises(IRValidationError, match="integer"):
        validate_ir(replace(module, declarations=(real_x, *module.declarations[1:]),
                            event_processes=(initial_real, module.event_processes[1])))

    self_write = replace(module.event_processes[1], statements=(
        module.event_processes[1].statements[0],
        replace(module.event_processes[1].statements[1],
                target=replace(module.event_processes[1].statements[1].target, symbol="x")),
    ))
    with pytest.raises(IRValidationError, match="trigger"):
        validate_ir(replace(module, event_processes=(module.event_processes[0], self_write)))

    initial_write_y = replace(module.event_processes[0].statements[0], target=IRExpr(
        "e6", "reference", ValueType.INTEGER, module.span, symbol="y"))
    competing_initial = replace(module.event_processes[0], statements=(initial_write_y,))
    with pytest.raises(IRValidationError, match="writer") as writer_error:
        validate_ir(replace(module, event_processes=(competing_initial, module.event_processes[1])))
    assert writer_error.value.span == module.event_processes[1].statements[1].target.span

    branch_assignment = replace(module.event_processes[1].statements[1], id="s_branch",
                                target=replace(module.event_processes[1].statements[1].target,
                                               id="e8"),
                                value=replace(module.event_processes[1].statements[1].value,
                                              id="e9"))
    branch = IREventIf("s_if", IRExpr("e7", "literal", ValueType.INTEGER,
                                       module.span, literal_value=1),
                       (branch_assignment,), (), module.span)
    competing_branch = replace(module.event_processes[0], statements=(
        module.event_processes[0].statements[0], branch,
    ))
    with pytest.raises(IRValidationError, match="writer"):
        validate_ir(replace(module, event_processes=(competing_branch, module.event_processes[1])))

    plain = _schema_17_module(event_module, always_trigger=False)
    plain_process = replace(plain.event_processes[1], statements=(plain.event_processes[1].statements[1],))
    with pytest.raises(IRValidationError, match="positive delay"):
        validate_ir(replace(plain, event_processes=(plain.event_processes[0], plain_process)))


def test_schema_17_allows_cross_process_reads_but_16_keeps_conflict(event_module):
    module = _schema_17_module(event_module)
    assert validate_ir(module) is None

    legacy = replace(module, schema_version="1.6", event_processes=tuple(
        replace(process, trigger=None) for process in module.event_processes
    ))
    with pytest.raises(IRValidationError, match="process-order conflict") as conflict_error:
        validate_ir(legacy)
    assert conflict_error.value.span == legacy.event_processes[1].statements[1].value.span


@pytest.mark.parametrize("version", ["1.0", "1.1"])
def test_legacy_analog_bytes_survive_round_trip(sample_ir, version):
    module = replace(sample_ir, schema_version=version)
    if version == "1.0":
        module = replace(module, declarations=tuple(
            replace(item, port_direction=None) for item in module.declarations
        ))
    encoded = render_ir_json(module).encode("utf-8")
    assert render_ir_json(parse_ir_json(encoded.decode("utf-8"))).encode("utf-8") == encoded


@pytest.mark.parametrize("version", ["1.2", "1.3", "1.4", "1.5"])
def test_legacy_event_bytes_survive_round_trip(event_module, version):
    assignment = event_module.event_processes[0].statements[0]
    span = assignment.span
    statements = (assignment,)
    if version in {"1.3", "1.4", "1.5"}:
        statements = (IRDelay("s_delay", 0, span), *statements)
    if version in {"1.4", "1.5"}:
        statements = (*statements, IRNonblockingAssignment(
            "s_nba", replace(assignment.target, id="e_nba_target"),
            replace(assignment.value, id="e_nba_value"), span,
        ))
    if version == "1.5":
        condition = IRExpr("e_cond", "literal", ValueType.INTEGER, span, literal_value=1)
        statements = (IREventIf("s_if", condition, statements, (), span),)
    module = replace(event_module, schema_version=version, event_processes=(
        replace(event_module.event_processes[0], statements=statements),
    ))
    encoded = render_ir_json(module).encode("utf-8")
    assert render_ir_json(parse_ir_json(encoded.decode("utf-8"))).encode("utf-8") == encoded


def test_schema_12_event_nodes_round_trip_and_have_exact_fields(event_module):
    rendered = render_ir_json(event_module)
    data = json.loads(rendered)

    assert data["event_processes"][0]["kind"] == "initial"
    assert data["event_processes"][0]["statements"][0]["target"]["span"] == data["span"]
    assert set(data) == {
        "schema_version", "name", "ports", "declarations", "analog_processes",
        "event_processes", "span",
    }
    assert set(data["event_processes"][0]) == {"id", "kind", "statements", "span"}
    assert set(data["event_processes"][0]["statements"][0]) == {
        "kind", "id", "target", "value", "span",
    }
    assert data["event_processes"][0]["statements"][0]["kind"] == "blocking_assignment"
    assert parse_ir_json(rendered) == event_module


def test_schema_12_rejects_unknown_event_statement_kind(event_module):
    data = json.loads(render_ir_json(event_module))
    data["event_processes"][0]["statements"][0]["kind"] = "nonblocking_assignment"
    with pytest.raises(IRValidationError, match="blocking assignment kind"):
        parse_ir_json(json.dumps(data))


@pytest.mark.parametrize("mutation, message", [
    (lambda d: d.update(initializer=None), "requires an initializer"),
    (lambda d: d.update(kind="integer"), "declaration kind"),
    (lambda d: d["initializer"].update(operator="/"), "event expression operator"),
    (lambda d: d["initializer"].update(kind="conditional", operator=None), "event expression kind"),
])
def test_schema_12_rejects_invalid_parameter_json(event_module, mutation, message):
    data = json.loads(render_ir_json(event_module))
    parameter = data["declarations"][1]
    if message.startswith("event expression"):
        initializer = parameter["initializer"]
        initializer["kind"] = "binary" if "operator" in message else "conditional"
        initializer["literal_value"] = None
        initializer["operands"] = [
            dict(initializer, id=f"extra-{index}", kind="literal", literal_value=index + 1,
                 symbol=None, operator=None, operands=[])
            for index in range(2 if "operator" in message else 3)
        ]
    mutation(parameter)
    with pytest.raises(IRValidationError, match=message):
        parse_ir_json(json.dumps(data))


def test_process_conflict_uses_declaration_order_for_multiple_variables(event_module):
    span = event_module.span
    z = replace(event_module.declarations[0], id="d3", name="z")
    a = replace(event_module.declarations[0], id="d4", name="a")
    def make_assignment(prefix, name, source_span):
        return IRBlockingAssignment(
            prefix + "s", IRExpr(prefix + "t", "reference", ValueType.INTEGER, source_span, symbol=name),
            IRExpr(prefix + "v", "literal", ValueType.INTEGER, span, literal_value=1), span)
    first = IREventProcess("p1", "initial", (
        make_assignment("1z", "z", span), make_assignment("1a", "a", span)), span)
    later_z_span = SourceSpan("m.vams", SourcePosition(20, 2, 1), SourcePosition(21, 2, 2))
    second = IREventProcess("p2", "initial", (
        make_assignment("2z", "z", later_z_span), make_assignment("2a", "a", span)), span)
    module = replace(event_module, declarations=(z, a, event_module.declarations[1]),
                     event_processes=(first, second))
    with pytest.raises(IRValidationError, match="variable 'z'") as error:
        validate_ir(module)
    assert error.value.span == later_z_span


def test_schema_11_has_no_event_process_field_and_rejects_it(sample_ir):
    legacy = replace(sample_ir, schema_version="1.1")
    data = json.loads(render_ir_json(legacy))
    assert "event_processes" not in data

    data["event_processes"] = []
    with pytest.raises(IRValidationError):
        parse_ir_json(json.dumps(data))


def test_event_process_write_write_conflict_points_to_later_target(event_module):
    first = event_module.event_processes[0]
    second_target = replace(first.statements[0].target, id="e3", span=SourceSpan(
        "m.vams", SourcePosition(10, 2, 1), SourcePosition(11, 2, 2),
    ))
    second = replace(first, id="p1", statements=(replace(
        first.statements[0], id="s1", target=second_target,
        value=replace(first.statements[0].value, id="e4"),
    ),))
    module = replace(event_module, event_processes=(first, second))

    with pytest.raises(IRValidationError, match="process-order conflict") as error:
        validate_ir(module)
    assert error.value.span == second_target.span


def test_event_processes_may_read_the_same_parameter(event_module):
    first = event_module.event_processes[0]
    value = replace(first.statements[0].value, id="e3")
    second_target = replace(first.statements[0].target, id="e4", symbol="y")
    second_variable = replace(event_module.declarations[0], id="d3", name="y")
    second = replace(first, id="p1", statements=(replace(
        first.statements[0], id="s1", target=second_target, value=value,
    ),))
    assert validate_ir(replace(
        event_module, declarations=(*event_module.declarations, second_variable),
        event_processes=(first, second),
    )) is None


def test_event_schema_rejects_non_variable_target(event_module):
    assignment = event_module.event_processes[0].statements[0]
    bad = replace(assignment, target=replace(assignment.target, kind="literal", symbol=None,
                                              literal_value=1))
    process = replace(event_module.event_processes[0], statements=(bad,))
    with pytest.raises(IRValidationError, match="target must be a variable reference"):
        validate_ir(replace(event_module, event_processes=(process,)))


def test_event_integer_range_allows_unary_minimum_only(event_module):
    span = event_module.span
    minimum_magnitude = IRExpr("e3", "literal", ValueType.INTEGER, span, literal_value=1 << 31)
    negative_minimum = IRExpr("e4", "unary", ValueType.INTEGER, span,
                              operands=(minimum_magnitude,), operator="-")
    assignment = replace(event_module.event_processes[0].statements[0], value=negative_minimum)
    process = replace(event_module.event_processes[0], statements=(assignment,))
    assert validate_ir(replace(event_module, event_processes=(process,))) is None

    too_large = replace(assignment, value=minimum_magnitude)
    with pytest.raises(IRValidationError, match="32-bit range"):
        validate_ir(replace(event_module, event_processes=(replace(process, statements=(too_large,)),)))


def _with_event_value(event_module, value):
    assignment = replace(event_module.event_processes[0].statements[0], value=value)
    process = replace(event_module.event_processes[0], statements=(assignment,))
    return replace(event_module, event_processes=(process,))


@pytest.mark.parametrize("operator", ["!", "/", "==", "&&"])
def test_event_expression_rejects_operators_outside_subset(event_module, operator):
    span = event_module.span
    left = IRExpr("e3", "literal", ValueType.INTEGER, span, literal_value=1)
    if operator == "!":
        value = IRExpr("e4", "unary", ValueType.BOOLEAN, span, (left,), operator=operator)
    else:
        right = IRExpr("e4", "literal", ValueType.INTEGER, span, literal_value=2)
        result_type = ValueType.BOOLEAN if operator in {"==", "&&"} else ValueType.INTEGER
        value = IRExpr("e5", "binary", result_type, span, (left, right), operator=operator)
    with pytest.raises(IRValidationError):
        validate_ir(_with_event_value(event_module, value))


def test_event_expression_rejects_conditional(event_module):
    span = event_module.span
    operands = tuple(IRExpr(f"e{i}", "literal", ValueType.INTEGER, span, literal_value=i)
                     for i in range(3, 6))
    value = IRExpr("e6", "conditional", ValueType.INTEGER, span, operands)
    with pytest.raises(IRValidationError, match="event expression kind"):
        validate_ir(_with_event_value(event_module, value))


def test_real_event_assignment_rejects_boolean_value(event_module):
    span = event_module.span
    real_variable = replace(event_module.declarations[0], id="d3", name="r",
                            value_type=ValueType.REAL)
    target = IRExpr("e3", "reference", ValueType.REAL, span, symbol="r")
    left = IRExpr("e4", "literal", ValueType.INTEGER, span, literal_value=1)
    right = IRExpr("e5", "literal", ValueType.INTEGER, span, literal_value=2)
    boolean = IRExpr("e6", "binary", ValueType.BOOLEAN, span, (left, right), operator="<")
    assignment = replace(event_module.event_processes[0].statements[0], target=target, value=boolean)
    process = replace(event_module.event_processes[0], statements=(assignment,))
    module = replace(event_module, declarations=(*event_module.declarations, real_variable),
                     event_processes=(process,))
    with pytest.raises(IRValidationError, match="event assignment value must be numeric"):
        validate_ir(module)


@pytest.mark.parametrize("operator", ["+", "-", "*"])
def test_event_expression_accepts_supported_binary_arithmetic(event_module, operator):
    span = event_module.span
    left = IRExpr("e3", "literal", ValueType.INTEGER, span, literal_value=4)
    right = IRExpr("e4", "literal", ValueType.INTEGER, span, literal_value=2)
    value = IRExpr("e5", "binary", ValueType.INTEGER, span, (left, right), operator=operator)
    assert validate_ir(_with_event_value(event_module, value)) is None
