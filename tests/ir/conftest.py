# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import pytest

from amsforge.frontend.semantic import Domain, ValueType
from amsforge.frontend.source import SourcePosition, SourceSpan
from amsforge.ir.model import IRContribution, IRDeclaration, IRExpr, IRModule, IRProcess


@pytest.fixture
def sample_ir():
    span = SourceSpan("m.vams", SourcePosition(0, 1, 1), SourcePosition(5, 1, 6))
    declaration = IRDeclaration("d0", "a", "electrical", ValueType.REAL, Domain.ANALOG, span)
    reference = IRExpr("e0", "reference", ValueType.REAL, span, symbol="a")
    target = IRExpr("e1", "probe_v", ValueType.REAL, span, operands=(reference,))
    value = IRExpr("e2", "literal", ValueType.INTEGER, span, literal_value=1)
    process = IRProcess("p0", (IRContribution("s0", target, value, span),), span)
    return IRModule("1.0", "m", (), (declaration,), (process,), span)
