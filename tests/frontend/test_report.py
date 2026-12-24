# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Public M1.1 analysis report contract."""

import json
from pathlib import Path

import pytest

from amsforge.frontend.analyzer import AnalysisResult, ClassifiedConstruct, analyze_source, analyze_text
from amsforge.frontend.diagnostics import Diagnostic, DiagnosticCategory, Severity, SupportStatus
from amsforge.frontend.report import build_report, render_json, render_text
from amsforge.frontend.source import SourcePosition, SourceSpan


CORPUS = Path(__file__).parent / "corpus"


def test_classified_construct_requires_target_for_deferred_status():
    span = SourceSpan("model.vams", SourcePosition(0, 1, 1), SourcePosition(1, 1, 2))

    with pytest.raises(ValueError, match="deferred.*target milestone"):
        ClassifiedConstruct("initial", span, SupportStatus.DEFERRED)


def test_classified_construct_rejects_target_for_non_deferred_status():
    span = SourceSpan("model.vams", SourcePosition(0, 1, 1), SourcePosition(1, 1, 2))

    with pytest.raises(ValueError, match="only deferred"):
        ClassifiedConstruct("analog", span, SupportStatus.SUPPORTED, "v0.2")


def test_classified_construct_rejects_string_support_status():
    span = SourceSpan("model.vams", SourcePosition(0, 1, 1), SourcePosition(1, 1, 2))

    with pytest.raises(TypeError, match="SupportStatus"):
        ClassifiedConstruct("initial", span, "deferred", "v0.2")


def test_supported_initial_and_deferred_always_report_their_own_statuses():
    result = analyze_text("module m; integer x; initial x=1; always @x #2 x=2; endmodule", "processes.vams")
    report = build_report(result, "processes.vams")

    assert report.status == "deferred"
    assert report.summary.supported >= 1
    assert report.summary.deferred >= 1
    assert report.summary.unsupported == 0
    assert report.summary.invalid == 0
    assert any(item["kind"] == "initial" and item["status"] == "supported" for item in report.constructs)
    assert any(item["kind"] == "always" and item["status"] == "deferred" for item in report.constructs)
    assert sum((report.summary.supported, report.summary.deferred, report.summary.unsupported, report.summary.invalid)) == len(report.constructs)


def test_unsupported_aggregates_to_error_and_keeps_call_in_inventory():
    report = build_report(analyze_source(CORPUS / "unsupported_laplace.vams"), "unsupported_laplace.vams")

    assert report.status == "error"
    assert report.summary.unsupported >= 1
    calls = [item for item in report.constructs if item["kind"] == "call:laplace_nd"]
    assert len(calls) == 1
    assert calls[0]["status"] == "unsupported"


def test_recognized_generic_construct_is_counted_once_by_final_status():
    result = analyze_text("module m; function real f; endfunction endmodule", "function.vams")
    report = build_report(result, "function.vams")

    functions = [item for item in report.constructs if item["kind"] == "function"]
    assert len(functions) == 1
    assert functions[0]["status"] == "unsupported"
    assert report.summary.unsupported >= 1
    assert sum((report.summary.supported, report.summary.deferred, report.summary.unsupported, report.summary.invalid)) == len(report.constructs)


def test_invalid_parse_has_error_status_and_source_located_inventory():
    result = analyze_source(CORPUS / "invalid_syntax.vams")
    assert len(result.classified_constructs) == 1
    assert result.classified_constructs[0].kind == "source"

    report = build_report(result, "invalid_syntax.vams")

    assert report.status == "error"
    assert report.summary.invalid == 1
    assert len(report.constructs) == 1
    assert report.constructs[0]["status"] == "invalid"
    assert report.constructs[0]["source_span"]["start_line"] > 0


def test_canonical_json_is_byte_equivalent_across_repeated_analysis():
    path = CORPUS / "supported_basic.vams"
    first = render_json(build_report(analyze_source(path), str(path)))
    second = render_json(build_report(analyze_source(path), str(path)))

    assert first.encode("utf-8") == second.encode("utf-8")
    assert first.endswith("\n")
    assert not first.endswith("\n\n")
    assert first == json.dumps(json.loads(first), sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n"
    payload = json.loads(first)
    assert payload["schema_version"] == "1.0"
    assert payload["tool"] == "amsforge"
    assert payload["command"] == "analyze"
    assert payload["status"] == "supported"
    assert payload["source"] == {"path": str(path)}
    assert payload["summary"] == {"supported": len(payload["constructs"]), "deferred": 0, "unsupported": 0, "invalid": 0}


def test_json_keeps_utf8_source_path_and_canonical_diagnostic_order():
    path = "回路.vams"
    at_start = SourceSpan(path, SourcePosition(0, 1, 1), SourcePosition(2, 1, 3))
    at_end = SourceSpan(path, SourcePosition(2, 1, 3), SourcePosition(3, 1, 4))
    later = Diagnostic("AF2002", Severity.ERROR, DiagnosticCategory.SEMANTIC, "later", at_end, "x", SupportStatus.INVALID)
    tied_code_b = Diagnostic("AF3001", Severity.ERROR, DiagnosticCategory.SUPPORT, "B", at_start, "x", SupportStatus.UNSUPPORTED)
    tied_message_b = Diagnostic("AF2002", Severity.ERROR, DiagnosticCategory.SEMANTIC, "B", at_start, "x", SupportStatus.INVALID)
    tied_message_a = Diagnostic("AF2002", Severity.ERROR, DiagnosticCategory.SEMANTIC, "A", at_start, "x", SupportStatus.INVALID)
    report = build_report(AnalysisResult(
        None, (later, tied_code_b, tied_message_b, tied_message_a), None,
        (ClassifiedConstruct("source", at_start, SupportStatus.INVALID),),
    ), path)
    rendered = render_json(report)
    payload = json.loads(rendered)

    assert "回路.vams" in rendered
    assert "\\u56de" not in rendered
    assert [item["message"] for item in payload["diagnostics"]] == ["A", "B", "B", "later"]
    assert [item["code"] for item in payload["diagnostics"]] == ["AF2002", "AF2002", "AF3001", "AF2002"]
    assert payload["diagnostics"][0]["source_span"]["file"] == path
    assert payload["summary"]["invalid"] == 1
    assert len(payload["constructs"]) == 1


def test_construct_inventory_uses_source_order_not_grouped_semantic_fields():
    source = "module m; real a; initial begin a = 1; end real b; analog begin V(a) <+ b; end endmodule"
    report = build_report(analyze_text(source, "order.vams"), "order.vams")
    starts = [item["source_span"]["start_offset"] for item in report.constructs]

    assert starts == sorted(starts)
    assert [item["kind"] for item in report.constructs if item["kind"].startswith("declaration:")] == ["declaration:real", "declaration:real"]


def test_text_includes_status_source_counts_and_one_located_line_per_diagnostic():
    result = analyze_source(CORPUS / "deferred_initial.vams")
    report = build_report(result, "deferred_initial.vams")
    rendered = render_text(report)

    assert "deferred" in rendered
    assert "deferred_initial.vams" in rendered
    assert f"supported={report.summary.supported}" in rendered
    assert f"deferred={report.summary.deferred}" in rendered
    assert f"unsupported={report.summary.unsupported}" in rendered
    assert f"invalid={report.summary.invalid}" in rendered
    assert rendered.count("AF3002") == sum(item.code == "AF3002" for item in result.diagnostics)
    for diagnostic in result.diagnostics:
        assert f"{diagnostic.span.path}:{diagnostic.span.start.line}:{diagnostic.span.start.column}:" in rendered
        if diagnostic.support_status is SupportStatus.DEFERRED:
            assert diagnostic.target_milestone in rendered


def test_nested_analog_if_inventory_is_complete():
    source = ("module m; electrical a; analog begin "
              "if (1) V(a)<+1; else V(a)<+0; end endmodule")
    report = build_report(analyze_text(source, "m.vams"), "m.vams")

    assert sum(item["kind"] == "contribution" for item in report.constructs) == 2
    assert sum(item["kind"] == "if" for item in report.constructs) == 1
    assert render_json(report) == render_json(
        build_report(analyze_text(source, "m.vams"), "m.vams")
    )
