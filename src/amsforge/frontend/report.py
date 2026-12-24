# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Versioned, deterministic source analysis reports."""

from __future__ import annotations

from dataclasses import dataclass
import json

from amsforge.frontend.analyzer import AnalysisResult
from amsforge.frontend.diagnostics import Diagnostic, SupportStatus
from amsforge.frontend.semantic import SemanticStatement
from amsforge.frontend.source import SourceSpan


ANALYSIS_SCHEMA_VERSION = "1.0"


@dataclass(frozen=True, slots=True)
class AnalysisSummary:
    supported: int
    deferred: int
    unsupported: int
    invalid: int


@dataclass(frozen=True, slots=True)
class AnalysisReport:
    schema_version: str
    tool: str
    command: str
    status: str
    source_path: str
    summary: AnalysisSummary
    constructs: tuple[dict[str, object], ...]
    diagnostics: tuple[Diagnostic, ...]


_STATUS_PRIORITY = {
    SupportStatus.SUPPORTED: 0,
    SupportStatus.DEFERRED: 1,
    SupportStatus.UNSUPPORTED: 2,
    SupportStatus.INVALID: 3,
}


def _entry(
    kind: str, span: SourceSpan, status: SupportStatus, milestone: str | None,
) -> dict[str, object]:
    entry: dict[str, object] = {
        "kind": kind,
        "source_span": span.to_dict(),
        "status": status.value,
    }
    if milestone is not None:
        entry["target_milestone"] = milestone
    return entry


def _inventory(result: AnalysisResult) -> tuple[dict[str, object], ...]:
    nodes: list[tuple[str, SourceSpan, SupportStatus, str | None]] = []

    def add_statement(statement: SemanticStatement) -> None:
        nodes.append((
            statement.kind, statement.span, statement.support_status,
            statement.target_milestone,
        ))
        for child in (*statement.then_statements, *statement.else_statements):
            add_statement(child)

    module = result.semantic_module
    if module is not None:
        nodes.append(("module", module.span, module.support_status, module.target_milestone))
        nodes.extend(
            (item.kind, item.span, item.support_status, item.target_milestone)
            for item in module.declarations
        )
        for process in module.processes:
            nodes.append((process.kind, process.span, process.support_status, process.target_milestone))
            for statement in process.statements:
                add_statement(statement)
    if result.semantic_ast is not None:
        nodes.extend(
            (item.kind, item.span, item.support_status, item.target_milestone)
            for item in result.semantic_ast.expressions
        )
    nodes.extend(
        (item.kind, item.span, item.support_status, item.target_milestone)
        for item in result.classified_constructs
    )
    if not nodes:
        raise ValueError("analysis result has no classified source constructs")

    unique: dict[tuple[str, SourceSpan], tuple[str, SourceSpan, SupportStatus, str | None]] = {}
    for node in nodes:
        key = (node[0], node[1])
        previous = unique.get(key)
        if previous is None or _STATUS_PRIORITY[node[2]] > _STATUS_PRIORITY[previous[2]]:
            unique[key] = node
    ordered = sorted(
        unique.values(),
        key=lambda item: (
            item[1].path, item[1].start.offset, item[1].end.offset, item[0],
        ),
    )
    return tuple(_entry(*item) for item in ordered)


def build_report(result: AnalysisResult, source_path: str) -> AnalysisReport:
    """Aggregate a completed frontend analysis without revisiting semantics."""
    diagnostics = tuple(sorted(
        result.diagnostics,
        key=lambda item: (
            item.span.path, item.span.start.offset, item.span.end.offset,
            item.code, item.message,
        ),
    ))
    constructs = _inventory(result)
    counts = {status.value: 0 for status in SupportStatus}
    for construct in constructs:
        counts[construct["status"]] += 1
    summary = AnalysisSummary(**counts)
    status = (
        "error" if summary.unsupported or summary.invalid
        else "deferred" if summary.deferred
        else "supported"
    )
    return AnalysisReport(
        ANALYSIS_SCHEMA_VERSION, "amsforge", "analyze", status,
        source_path, summary, constructs, diagnostics,
    )


def _diagnostic_data(diagnostic: Diagnostic) -> dict[str, object]:
    data: dict[str, object] = {
        "code": diagnostic.code,
        "severity": diagnostic.severity.value,
        "category": diagnostic.category.value,
        "message": diagnostic.message,
        "source_span": diagnostic.span.to_dict(),
        "construct": diagnostic.construct,
        "support_status": diagnostic.support_status.value,
    }
    if diagnostic.target_milestone is not None:
        data["target_milestone"] = diagnostic.target_milestone
    if diagnostic.notes:
        data["notes"] = list(diagnostic.notes)
    return data


def render_json(report: AnalysisReport) -> str:
    payload = {
        "schema_version": report.schema_version,
        "tool": report.tool,
        "command": report.command,
        "status": report.status,
        "source": {"path": report.source_path},
        "summary": {
            "supported": report.summary.supported,
            "deferred": report.summary.deferred,
            "unsupported": report.summary.unsupported,
            "invalid": report.summary.invalid,
        },
        "constructs": list(report.constructs),
        "diagnostics": [_diagnostic_data(item) for item in report.diagnostics],
    }
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n"


def render_text(report: AnalysisReport) -> str:
    lines = [
        f"Status: {report.status}",
        f"Source: {report.source_path}",
        (
            f"Summary: supported={report.summary.supported} "
            f"deferred={report.summary.deferred} "
            f"unsupported={report.summary.unsupported} "
            f"invalid={report.summary.invalid}"
        ),
    ]
    for diagnostic in report.diagnostics:
        location = diagnostic.span.start
        line = (
            f"{diagnostic.span.path}:{location.line}:{location.column}: "
            f"{diagnostic.severity.value} {diagnostic.code}: {diagnostic.message}"
        )
        if diagnostic.target_milestone is not None:
            line += f" (target: {diagnostic.target_milestone})"
        lines.append(line)
    return "\n".join(lines) + "\n"
