# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Centralized milestone policy for recognized Verilog-AMS constructs."""

from __future__ import annotations

from dataclasses import dataclass

from amsforge.frontend.diagnostics import SupportStatus


@dataclass(frozen=True, slots=True)
class SupportDecision:
    status: SupportStatus
    target_milestone: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.status, SupportStatus):
            raise TypeError("support decision status must be a SupportStatus")
        if self.status is SupportStatus.DEFERRED and not self.target_milestone:
            raise ValueError("deferred support decisions require a target milestone")
        if self.status is not SupportStatus.DEFERRED and self.target_milestone is not None:
            raise ValueError("only deferred support decisions may have a target milestone")


DEFERRED_CALLS = {
    "cross": "v0.3",
}

UNSUPPORTED_CALLS = {
    "timer",
    "laplace_nd",
    "laplace_np",
    "laplace_zd",
    "laplace_zp",
}

_SUPPORTED_CALLS = {"v", "i", "transition", "ddt", "idtmod"}
_EVENT_PROCESS_CONSTRUCTS = {
    "blocking_assignment",
    "nonblocking_assignment",
    "delay",
}


def classify_construct(name: str, context: str) -> SupportDecision:
    """Classify one construct using its source-level kind and semantic context."""
    normalized_name = name.strip().lower().replace("-", "_").replace(" ", "_")
    normalized_context = context.strip().lower().replace("-", "_")
    normalized_name = {
        "#delay": "delay",
        "event_if": "if",
        "simple_case": "case",
    }.get(normalized_name, normalized_name)

    if normalized_context == "process":
        if normalized_name in {"initial", "always"}:
            return SupportDecision(SupportStatus.SUPPORTED)
        if normalized_name == "analog":
            return SupportDecision(SupportStatus.SUPPORTED)
        return SupportDecision(SupportStatus.UNSUPPORTED)

    if normalized_context == "call":
        milestone = DEFERRED_CALLS.get(normalized_name)
        if milestone is not None:
            return SupportDecision(SupportStatus.DEFERRED, milestone)
        if normalized_name in UNSUPPORTED_CALLS:
            return SupportDecision(SupportStatus.UNSUPPORTED)
        if normalized_name in _SUPPORTED_CALLS:
            return SupportDecision(SupportStatus.SUPPORTED)
        return SupportDecision(SupportStatus.UNSUPPORTED)

    if normalized_context in {"event_process", "event"}:
        if normalized_name in {"blocking_assignment", "nonblocking_assignment"}:
            return SupportDecision(SupportStatus.SUPPORTED)
        if normalized_name == "delay":
            return SupportDecision(SupportStatus.SUPPORTED)
        if normalized_name in {"posedge", "negedge"}:
            return SupportDecision(SupportStatus.SUPPORTED)
        if normalized_name in {"if", "case"}:
            return SupportDecision(SupportStatus.SUPPORTED)
        if normalized_name in _EVENT_PROCESS_CONSTRUCTS:
            return SupportDecision(SupportStatus.DEFERRED, "v0.2")
        return SupportDecision(SupportStatus.UNSUPPORTED)

    if normalized_context in {"analog_process", "analog"}:
        if normalized_name == "if":
            return SupportDecision(SupportStatus.SUPPORTED)
        return SupportDecision(SupportStatus.UNSUPPORTED)

    return SupportDecision(SupportStatus.UNSUPPORTED)
