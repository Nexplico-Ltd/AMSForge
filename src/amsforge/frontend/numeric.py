# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Numeric token conversion with explicit engineering-suffix bounds."""
from decimal import Decimal
import math

from amsforge.frontend.source import SourceSpan


class NumericLiteralError(ValueError):
    def __init__(self, message: str, span: SourceSpan):
        super().__init__(message)
        self.span = span


def parse_numeric_literal(text: str, span: SourceSpan) -> int | float:
    if text[-1:] in {'K', 'p'}:
        number = Decimal(text[:-1])
        sign, digits, exponent = number.as_tuple()
        scaled = Decimal((sign, digits, exponent + (3 if text[-1] == 'K' else -12)))
        value = float(scaled)
        if not math.isfinite(value):
            raise NumericLiteralError('scaled numeric literal is not finite', span)
        if scaled != 0 and value == 0:
            raise NumericLiteralError('scaled numeric literal underflows binary64', span)
        return value
    return float(text) if any(c in text for c in '.eE') else int(text)
