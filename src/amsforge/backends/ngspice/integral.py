# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Backend-only circular integral expansion with one native analog state."""
from dataclasses import replace
from amsforge.frontend.semantic import ValueType
from amsforge.backends.ngspice.model import (
    BackendDeclaration, BackendExpr, BackendIntegral, BackendModule, BackendStatement,
)


def _integrals(expr: BackendExpr | None):
    if expr is None:
        return
    if expr.kind == 'idtmod':
        yield expr
    for operand in expr.operands:
        yield from _integrals(operand)


def _time_invariant(expr: BackendExpr, parameters: set[str]) -> bool:
    if expr.kind=='literal':
        return type(expr.value) in (int, float)
    if expr.kind=='reference':
        return expr.name in parameters
    if expr.kind=='unary' and expr.operator in ('+', '-'):
        return all(_time_invariant(item, parameters) for item in expr.operands)
    if expr.kind=='binary' and expr.operator in ('+', '-', '*', '/', '**'):
        return all(_time_invariant(item, parameters) for item in expr.operands)
    return False


def lower_integrals(module: BackendModule) -> BackendModule:
    """Hoist supported circular integrals while retaining original identities."""
    from amsforge.backends.ngspice.lower import BackendLoweringError

    reserved = set(module.names) | set(module.names.values()) | {d.name for d in module.declarations}
    declarations = list(module.declarations)
    states = list(module.integrals)
    index = 0
    parameters={d.name for d in module.declarations if d.kind=='parameter'}

    def statements(items, conditional=False):
        nonlocal index
        result = []
        for statement in items:
            calls = tuple(_integrals(statement.value))
            if calls:
                call = calls[0]
                if conditional:
                    raise BackendLoweringError('conditional analog integral state is unsupported', call.span)
                if statement.kind != 'analog_assignment' or statement.value.kind != 'idtmod' or len(calls) != 1:
                    raise BackendLoweringError('analog integral requires a direct local assignment', call.span)
                while f'__af_integral_{index}' in reserved:
                    index += 1
                name = f'__af_integral_{index}'
                index += 1
                reserved.add(name)
                frequency, initial, modulus = call.operands
                metadata = dict(ir_id=call.ir_id, origin_id=statement.origin_id)
                ref = BackendExpr('reference', call.span, name=name, **metadata)
                zero = BackendExpr('literal', call.span, value=0.0, **metadata)
                constant = None
                if frequency.kind=='binary' and frequency.operator=='+':
                    left, right = frequency.operands
                    left_constant=_time_invariant(left, parameters)
                    right_constant=_time_invariant(right, parameters)
                    if left_constant != right_constant:
                        constant, frequency = (left, right) if left_constant else (right, left)
                integral = BackendExpr('idt', call.span, (frequency, zero), **metadata)
                if constant is not None:
                    time=BackendExpr('abstime', call.span, **metadata)
                    drift=BackendExpr('binary', call.span, (constant, time), operator='*', **metadata)
                    integral=BackendExpr('binary', call.span, (drift, integral), operator='+', **metadata)
                unwrapped = BackendExpr('binary', call.span, (initial, integral), operator='+', **metadata)
                ratio = BackendExpr('binary', call.span, (ref, modulus), operator='/', **metadata)
                floor = BackendExpr('floor', call.span, (ratio,), **metadata)
                product = BackendExpr('binary', call.span, (modulus, floor), operator='*', **metadata)
                wrapped = BackendExpr('binary', call.span, (ref, product), operator='-', **metadata)
                declarations.append(BackendDeclaration('real', name, ValueType.REAL, call.span))
                states.append(BackendIntegral(name, call.ir_id, statement.origin_id, call.span,
                    constant.ir_id if constant is not None else None))
                result.append(BackendStatement('analog_assignment', call.span, target=ref,
                                               value=unwrapped, **metadata))
                result.append(replace(statement, value=wrapped))
            elif statement.kind == 'if':
                result.append(replace(statement,
                    then_statements=statements(statement.then_statements, True),
                    else_statements=statements(statement.else_statements, True)))
            else:
                result.append(statement)
        return tuple(result)

    processes = tuple(statements(process) for process in module.processes)
    return replace(module, declarations=tuple(declarations), processes=processes, integrals=tuple(states))


def integral_provenance(module: BackendModule) -> dict[str, object]:
    """Describe generated states without changing legacy artifact contracts."""
    from dataclasses import asdict

    if not module.integrals:
        return {}
    return {
        'analog_integral_strategy': ('constant-frequency-split-integral-modulo-v2'
            if any(state.constant_frequency_ir_expr_id is not None for state in module.integrals)
            else 'zero-origin-integral-modulo-v1'),
        'generated_integrals': [
            {'helper_name': state.helper_name, 'ir_expr_id': state.ir_expr_id,
             'origin_id': state.origin_id, 'span': asdict(state.span),
             **({'constant_frequency_ir_expr_id':state.constant_frequency_ir_expr_id}
                if state.constant_frequency_ir_expr_id is not None else {})}
            for state in module.integrals
        ],
    }
