# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Preserve AMSForge analysis reports and attach documented next checks."""

from __future__ import annotations

import json
import argparse
from collections.abc import Sequence
from pathlib import Path
import subprocess
import sys
from typing import Any


_ANALYSIS_SCHEMA = "1.0"
_HELPER_SCHEMA = "1.0"
_STATUSES = {"supported", "deferred", "unsupported", "invalid"}
_CATEGORIES = {"syntax", "semantic", "support", "domain", "structure"}
_SEVERITIES = {"info", "warning", "error"}
_SUMMARY_FIELDS = ("supported", "deferred", "unsupported", "invalid")
_SPAN_FIELDS = (
    "file", "start_offset", "start_line", "start_column",
    "end_offset", "end_line", "end_column",
)
_GUIDANCE = {
    "syntax": (
        "Inspect the reported source span and compare the syntax with the documented language subset.",
        "docs/VERILOG_AMS_SUBSET.md",
    ),
    "semantic": (
        "Inspect the reported source span, declaration and names, then use the compiler message to guide the next check.",
        "docs/VERILOG_AMS_SUBSET.md",
    ),
    "support": (
        "Check whether the reported construct is supported, deferred, or unsupported in the language subset.",
        "docs/VERILOG_AMS_SUBSET.md",
    ),
    "domain": (
        "Check the documented source-domain restrictions that apply to the reported construct.",
        "docs/ARCHITECTURE.md",
    ),
    "structure": (
        "Check the documented source and module structure expected by the frontend.",
        "docs/ARCHITECTURE.md",
    ),
}


def _object(value: object, field: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{field} must be an object")
    return value


def _string(value: object, field: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{field} must be a non-empty string")
    return value


def _integer(value: object, field: str, *, minimum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ValueError(f"{field} must be an integer greater than or equal to {minimum}")
    return value


def _validate_span(value: object, field: str) -> None:
    span = _object(value, field)
    for name in _SPAN_FIELDS:
        if name not in span:
            raise ValueError(f"{field}.{name} is required")
    _string(span["file"], f"{field}.file")
    for name in ("start_offset", "end_offset"):
        _integer(span[name], f"{field}.{name}", minimum=0)
    for name in ("start_line", "start_column", "end_line", "end_column"):
        _integer(span[name], f"{field}.{name}", minimum=1)
    if span["start_offset"] > span["end_offset"]:
        raise ValueError(f"{field} start_offset must not exceed end_offset")


def _validate_construct(value: object, index: int) -> None:
    field = f"constructs[{index}]"
    construct = _object(value, field)
    _string(construct.get("kind"), f"{field}.kind")
    status = construct.get("status")
    if not isinstance(status, str) or status not in _STATUSES:
        raise ValueError(f"{field}.status is invalid")
    if "source_span" not in construct:
        raise ValueError(f"{field}.source_span is required")
    _validate_span(construct["source_span"], f"{field}.source_span")
    if "target_milestone" in construct:
        _string(construct["target_milestone"], f"{field}.target_milestone")


def _validate_diagnostic(value: object, index: int) -> None:
    field = f"diagnostics[{index}]"
    diagnostic = _object(value, field)
    for name in ("code", "message", "construct"):
        _string(diagnostic.get(name), f"{field}.{name}")
    severity = diagnostic.get("severity")
    if not isinstance(severity, str) or severity not in _SEVERITIES:
        raise ValueError(f"{field}.severity is invalid")
    category = diagnostic.get("category")
    if not isinstance(category, str) or category not in _CATEGORIES:
        raise ValueError(f"{field}.category is invalid")
    support_status = diagnostic.get("support_status")
    if not isinstance(support_status, str) or support_status not in _STATUSES:
        raise ValueError(f"{field}.support_status is invalid")
    if "source_span" not in diagnostic:
        raise ValueError(f"{field}.source_span is required")
    _validate_span(diagnostic["source_span"], f"{field}.source_span")
    if "target_milestone" in diagnostic:
        _string(diagnostic["target_milestone"], f"{field}.target_milestone")
    if "notes" in diagnostic:
        notes = diagnostic["notes"]
        if not isinstance(notes, list) or any(not isinstance(note, str) for note in notes):
            raise ValueError(f"{field}.notes must be an array of strings")


def validate_report(report: object, cli_returncode: int) -> dict[str, Any]:
    """Validate a frontend report without rebuilding or mutating its fields."""
    if cli_returncode not in (0, 1):
        raise ValueError("analysis CLI return code must be 0 or 1")
    data = _object(report, "report")
    if data.get("schema_version") != _ANALYSIS_SCHEMA:
        raise ValueError("report.schema_version is not supported")
    if data.get("tool") != "amsforge":
        raise ValueError("report.tool must be 'amsforge'")
    if data.get("command") != "analyze":
        raise ValueError("report.command must be 'analyze'")
    status = data.get("status")
    if not isinstance(status, str) or status not in {"supported", "deferred", "error"}:
        raise ValueError("report.status is invalid")

    source = _object(data.get("source"), "report.source")
    _string(source.get("path"), "report.source.path")
    summary = _object(data.get("summary"), "report.summary")
    for name in _SUMMARY_FIELDS:
        if name not in summary:
            raise ValueError(f"report.summary.{name} is required")
        _integer(summary[name], f"report.summary.{name}", minimum=0)

    constructs = data.get("constructs")
    if not isinstance(constructs, list):
        raise ValueError("report.constructs must be an array")
    for index, construct in enumerate(constructs):
        _validate_construct(construct, index)
    diagnostics = data.get("diagnostics")
    if not isinstance(diagnostics, list):
        raise ValueError("report.diagnostics must be an array")
    for index, diagnostic in enumerate(diagnostics):
        _validate_diagnostic(diagnostic, index)

    expected_returncode = 0 if status in {"supported", "deferred"} else 1
    if cli_returncode != expected_returncode:
        raise ValueError("report.status does not agree with the CLI return code")
    return data


def guidance_for(report: dict[str, Any]) -> list[dict[str, Any]]:
    """Attach generic, source-document-backed checks in diagnostic order."""
    guidance = []
    for index, diagnostic in enumerate(report["diagnostics"]):
        next_check, documentation = _GUIDANCE[diagnostic["category"]]
        guidance.append({
            "diagnostic_index": index,
            "next_check": next_check,
            "documentation": documentation,
        })
    return guidance


def _error_envelope(
    state: str,
    message: str,
    stdout: str,
    stderr: str,
    cli_returncode: int | None,
) -> dict[str, Any]:
    envelope: dict[str, Any] = {
        "schema_version": _HELPER_SCHEMA,
        "state": state,
        "error": message,
        "stdout": stdout,
        "stderr": stderr,
    }
    if cli_returncode is not None:
        envelope["cli_returncode"] = cli_returncode
    return envelope


def envelope_from_output(stdout: str, stderr: str, cli_returncode: int) -> tuple[dict[str, Any], int]:
    """Parse a captured CLI response into an analysis or explicit error envelope."""
    if cli_returncode not in (0, 1):
        return _error_envelope(
            "execution_error", "analysis CLI exited abnormally", stdout, stderr, cli_returncode,
        ), 2
    if not stdout.strip() and cli_returncode != 0:
        return _error_envelope(
            "execution_error", "analysis CLI returned no report", stdout, stderr, cli_returncode,
        ), 2
    try:
        report = json.loads(stdout)
        validate_report(report, cli_returncode)
    except (json.JSONDecodeError, ValueError) as exc:
        return _error_envelope("report_error", str(exc), stdout, stderr, cli_returncode), 2

    return {
        "schema_version": _HELPER_SCHEMA,
        "state": "analysis",
        "cli_returncode": cli_returncode,
        "stderr": stderr,
        "report": report,
        "guidance": guidance_for(report),
    }, cli_returncode


def _captured_text(value: str | bytes | None) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value


def analyze_source(source: Path) -> tuple[dict[str, Any], int]:
    """Run only the existing frontend analyze command for one source file."""
    try:
        resolved_source = source.resolve()
        completed = subprocess.run(
            [
                sys.executable, "-m", "amsforge", "analyze", str(resolved_source),
                "--format", "json",
            ],
            shell=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )
    except subprocess.TimeoutExpired as exc:
        stdout = _captured_text(exc.stdout or exc.output)
        stderr = _captured_text(exc.stderr)
        return _error_envelope(
            "execution_error", "analysis CLI timed out after 30 seconds",
            stdout, stderr, None,
        ), 2
    except (OSError, ValueError) as exc:
        return _error_envelope(
            "execution_error", f"unable to launch analysis CLI: {exc}", "", "", None,
        ), 2

    return envelope_from_output(completed.stdout, completed.stderr, completed.returncode)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Analyze one Verilog-AMS source and preserve its diagnostics.")
    parser.add_argument("--source", required=True, type=Path, help="Verilog-AMS source file")
    args = parser.parse_args(argv)
    envelope, exit_code = analyze_source(args.source)
    rendered = json.dumps(envelope, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
    output = getattr(sys.stdout, "buffer", None)
    if output is None:
        sys.stdout.write(rendered)
    else:
        output.write(rendered.encode("utf-8"))
        output.flush()
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
