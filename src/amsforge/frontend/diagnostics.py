# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Structured diagnostics emitted by the AMSForge frontend."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from amsforge.frontend.source import SourceSpan


class Severity(str, Enum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


class DiagnosticCategory(str, Enum):
    SYNTAX = "syntax"
    SEMANTIC = "semantic"
    SUPPORT = "support"
    DOMAIN = "domain"
    STRUCTURE = "structure"


class SupportStatus(str, Enum):
    SUPPORTED = "supported"
    DEFERRED = "deferred"
    UNSUPPORTED = "unsupported"
    INVALID = "invalid"


@dataclass(frozen=True, slots=True)
class Diagnostic:
    code: str
    severity: Severity
    category: DiagnosticCategory
    message: str
    span: SourceSpan
    construct: str
    support_status: SupportStatus
    target_milestone: str | None = None
    notes: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.support_status, SupportStatus):
            raise TypeError("diagnostic support status must be a SupportStatus")
        if self.support_status is SupportStatus.DEFERRED and not self.target_milestone:
            raise ValueError("deferred diagnostics require a target milestone")
        if self.support_status is not SupportStatus.DEFERRED and self.target_milestone is not None:
            raise ValueError("only deferred diagnostics may have a target milestone")
