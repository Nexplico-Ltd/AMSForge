# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Backend-neutral, validated analog AMS-IR version 1.0."""

from amsforge.ir.codec import parse_ir_json, render_ir_json
from amsforge.ir.build import IRBuildError, build_analog_ir
from amsforge.ir.build_event import build_event_ir
from amsforge.ir.model import (
    IRAnalogAssignment, IRContribution, IRDeclaration, IRDelay, IREventCase, IREventCaseItem, IREventIf,
    IREventStatement, IRExpr, IRIf, IRModule, IRProcess, IRStatement,
    IRNonblockingAssignment,
)
from amsforge.ir.validate import IRValidationError, validate_ir

__all__ = [
    "IRBuildError", "build_analog_ir", "build_event_ir", "IRAnalogAssignment", "IRContribution", "IRDeclaration", "IRDelay", "IRExpr", "IRIf", "IRModule",
    "IREventCase", "IREventCaseItem", "IREventIf", "IREventStatement",
    "IRNonblockingAssignment", "IRProcess", "IRStatement", "IRValidationError", "parse_ir_json",
    "render_ir_json", "validate_ir",
]
