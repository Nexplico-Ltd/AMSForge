# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Build mixed IR using existing deterministic domain-specific builders."""
from dataclasses import replace
from amsforge.bridges.model import BridgeConfiguration
from amsforge.frontend.analyzer import AnalysisResult
from amsforge.frontend.semantic import Domain
from amsforge.ir.build import _Ids, _eligible, _fail, _map_module
from amsforge.ir.build_event import _check_event_eligibility, _map_event_module
from amsforge.ir.model import IRModule
from amsforge.ir.validate import IRValidationError, validate_ir


def build_mixed_ir(result: AnalysisResult, config: BridgeConfiguration) -> IRModule:
    _eligible(result)
    source, ast = result.semantic_module, result.semantic_ast
    assert source is not None and ast is not None
    if source.name != config.module:
        _fail('bridge configuration module does not match source module', source.span, 'bridge')
    if not any(p.domain is Domain.ANALOG for p in source.processes) or not any(p.domain is Domain.EVENT for p in source.processes):
        _fail('mixed compilation requires analog and event processes', source.span, 'module')
    symbols = {s.name: s for s in ast.symbols}

    event_reads = {name for p in source.processes if p.domain is Domain.EVENT for name in p.reads}
    parameters = {d.writes[0]: d for d in source.declarations if d.writes and symbols[d.writes[0]].kind == 'parameter'}
    def refs(expression):
        names = {expression.resolved_symbol.name} if expression.resolved_symbol is not None else set()
        for operand in expression.operands:
            names.update(refs(operand))
        return names
    pending = list(event_reads & parameters.keys())
    needed_parameters = set(pending)
    while pending:
        for expression in parameters[pending.pop()].expressions:
            for name in (refs(expression) & parameters.keys()) - needed_parameters:
                needed_parameters.add(name)
                pending.append(name)

    def view(domain):
        selected = {name for name, s in symbols.items()
                    if (s.kind == 'parameter' and (domain is Domain.ANALOG or name in needed_parameters))
                    or (s.kind != 'parameter' and (s.domain is Domain.ANALOG if domain is Domain.ANALOG else s.domain is Domain.NONE))}
        declarations = tuple(d for d in source.declarations if d.writes and d.writes[0] in selected)
        processes = tuple(p for p in source.processes if p.domain is domain)
        spans = [d.span for d in declarations] + [p.span for p in processes]
        expressions = tuple(e for e in ast.expressions if any(
            span.start.offset <= e.span.start.offset and e.span.end.offset <= span.end.offset for span in spans))
        return replace(result,
            semantic_ast=replace(ast, ports=source.ports if domain is Domain.ANALOG else (),
                                 symbols=tuple(s for s in ast.symbols if s.name in selected), expressions=expressions),
            semantic_module=replace(source, ports=source.ports if domain is Domain.ANALOG else (),
                                    declarations=declarations, processes=processes))
    ids = _Ids()
    analog = _map_module(view(Domain.ANALOG), ids)
    event_result = view(Domain.EVENT)
    _check_event_eligibility(event_result)
    event = _map_event_module(event_result, ids)
    declared = {d.name for d in analog.declarations}
    declarations = (*analog.declarations, *(d for d in event.declarations if d.name not in declared))
    declarations = tuple(sorted(declarations, key=lambda d: d.span.start.offset))
    module = IRModule('1.8', source.name, source.ports, declarations,
                      analog.analog_processes, source.span, event.event_processes, config.bridges)
    try:
        validate_ir(module)
    except IRValidationError as exc:
        _fail(str(exc), exc.span or source.span, 'mixed AMS-IR')
    return module
