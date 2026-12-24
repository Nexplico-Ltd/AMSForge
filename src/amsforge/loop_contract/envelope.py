# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Stage envelope (schema 1.0): builders, validator and canonical rendering."""
import hashlib
from pathlib import Path

import amsforge
from amsforge.verification.jsonio import canonical_json

SCHEMA_VERSION = "1.0"
STATUSES = ("ok", "failed", "error")
STAGES = ("analyze", "ir", "backend", "source", "testbench", "openvaf", "ngspice", "output", "simulate", "check")
ORIGINS = ("frontend", "lowering", "tool", "check")
SEVERITIES = ("info", "warning", "error")
COMMANDS = ("analyze", "compile", "simulate", "check")
LOG_TOOLS = ("openvaf", "ngspice")
LOG_STREAMS = ("stdout", "stderr")
LOG_LIMIT = 4096
_KEYS = {"schema_version", "tool", "command", "stage", "status", "exit_code",
         "diagnostics", "artifacts", "logs", "result"}
_DIAGNOSTIC_KEYS = {"code", "severity", "origin", "message", "span"}
_LOG_KEYS = {"tool", "stream", "excerpt", "truncated", "total_bytes"}
_ARTIFACT_KEYS = {"role", "path", "sha256"}


def _clean(text: str) -> str:
    """Replace characters that cannot be encoded as UTF-8 so rendering never fails."""
    return text.encode("utf-8", errors="replace").decode("utf-8")


def diagnostic(code: str, message: str, *, origin: str, severity: str = "error", span: dict | None = None) -> dict:
    if origin not in ORIGINS:
        raise ValueError(f"unknown diagnostic origin: {origin}")
    if severity not in SEVERITIES:
        raise ValueError(f"unknown diagnostic severity: {severity}")
    return {"code": code, "severity": severity, "origin": origin, "message": _clean(message), "span": span}


def log_entry(tool: str, stream: str, text: str) -> dict:
    if tool not in LOG_TOOLS:
        raise ValueError(f"unknown log tool: {tool}")
    if stream not in LOG_STREAMS:
        raise ValueError(f"unknown log stream: {stream}")
    data = text.encode("utf-8", errors="replace")
    excerpt = data[-LOG_LIMIT:].decode("utf-8", errors="ignore")
    return {"tool": tool, "stream": stream, "excerpt": excerpt,
            "truncated": len(data) > LOG_LIMIT, "total_bytes": len(data)}


def artifact(role: str, path: Path | str) -> dict:
    return {"role": role, "path": str(path), "sha256": hashlib.sha256(Path(path).read_bytes()).hexdigest()}


def build_envelope(*, command: str, stage: str, status: str, exit_code: int, diagnostics=(),
                   artifacts=(), logs=(), result: dict | None = None) -> dict:
    envelope = {
        "schema_version": SCHEMA_VERSION,
        "tool": {"name": "amsforge", "version": amsforge.__version__},
        "command": command, "stage": stage, "status": status, "exit_code": exit_code,
        "diagnostics": list(diagnostics), "artifacts": list(artifacts), "logs": list(logs), "result": result,
    }
    validate_envelope(envelope)
    return envelope


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(f"invalid envelope: {message}")


def validate_envelope(envelope: dict) -> None:
    _require(type(envelope) is dict and set(envelope) == _KEYS, "unexpected or missing top-level keys")
    _require(envelope["schema_version"] == SCHEMA_VERSION, "schema_version")
    _require(envelope["tool"] == {"name": "amsforge", "version": amsforge.__version__}, "tool")
    _require(envelope["command"] in COMMANDS, "command")
    _require(envelope["stage"] in STAGES, "stage")
    _require(envelope["status"] in STATUSES, "status")
    _require(type(envelope["exit_code"]) is int, "exit_code must be an integer")
    for entry in envelope["diagnostics"]:
        _require(type(entry) is dict and set(entry) == _DIAGNOSTIC_KEYS, "diagnostic keys")
        _require(entry["origin"] in ORIGINS and entry["severity"] in SEVERITIES, "diagnostic enums")
        _require(type(entry["code"]) is str and type(entry["message"]) is str, "diagnostic text")
        _require(entry["span"] is None or type(entry["span"]) is dict, "diagnostic span")
        _require(not (envelope["status"] == "ok" and entry["severity"] == "error"), "ok status with an error diagnostic")
    for entry in envelope["artifacts"]:
        _require(type(entry) is dict and set(entry) == _ARTIFACT_KEYS, "artifact keys")
    for entry in envelope["logs"]:
        _require(type(entry) is dict and set(entry) == _LOG_KEYS, "log keys")
        _require(entry["tool"] in LOG_TOOLS and entry["stream"] in LOG_STREAMS, "log tool or stream")
    _require(not envelope["logs"] or envelope["stage"] in LOG_TOOLS, "logs are only allowed on tool stages")
    _require(envelope["result"] is None or type(envelope["result"]) is dict, "result")


def render_envelope(envelope: dict) -> str:
    validate_envelope(envelope)
    return canonical_json(envelope).decode("utf-8")
