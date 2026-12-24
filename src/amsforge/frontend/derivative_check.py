# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Source context checks for the restricted analog derivative subset."""
from amsforge.analog_derivatives import DerivativeError, normalize_expression, validate_derivative_value
from amsforge.frontend.diagnostics import Diagnostic, DiagnosticCategory, Severity, SupportStatus
from amsforge.frontend.semantic import Domain
from amsforge.frontend.syntax import DeclarationKind, ProcessKind, SyntaxCall, SyntaxContribution


def check_source_derivatives(module, expressions, *, mixed=False):
    calls = [e for e in expressions if e.kind == 'call:ddt']
    if not calls:
        return ()
    lookup = {e.span:e for e in expressions}
    parameters = {}
    for declaration in module.declarations:
        if declaration.kind is DeclarationKind.PARAMETER:
            for item in declaration.declarators:
                if item.initializer is not None and item.initializer.span in lookup:
                    parameters[item.name]=normalize_expression(lookup[item.initializer.span])
    diagnostics=[]
    covered=set()

    def reject(message, span):
        diagnostics.append(Diagnostic('AF2010',Severity.ERROR,DiagnosticCategory.SEMANTIC,
                                      message,span,'ddt',SupportStatus.INVALID))
    if not mixed:
        for process in module.processes:
            if process.kind is not ProcessKind.ANALOG:
                continue
            for statement in process.statements:
                if not (isinstance(statement,SyntaxContribution) and isinstance(statement.target,SyntaxCall)
                        and statement.target.function.lower()=='i'):
                    continue
                nested = [e for e in calls if statement.value.span.start.offset<=e.span.start.offset
                          and e.span.end.offset<=statement.value.span.end.offset]
                if not nested:
                    continue
                covered.update(e.span for e in nested)
                try:
                    validate_derivative_value(normalize_expression(lookup[statement.value.span]),parameters)
                    for derivative in nested:
                        if len(derivative.operands)==1:
                            for ref in derivative.operands[0].operands:
                                symbol=ref.resolved_symbol
                                if (symbol is None or symbol.domain is not Domain.ANALOG
                                        or symbol.kind not in {'electrical','port'}):
                                    raise DerivativeError('ddt voltage probe requires electrical nodes',ref.span)
                except DerivativeError as error:
                    reject(str(error),error.span)
    for call in calls:
        if call.span not in covered:
            reject('ddt requires an unconditional pure-analog current contribution',call.span)
    return tuple(diagnostics)
