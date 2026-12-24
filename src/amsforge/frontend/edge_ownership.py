# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Conservative ownership proof for complementary binary edge processes."""


def complementary_writers(processes, symbol):
    """Admit exactly two opposite edges with only immediate blocking writes.

    Both syntax and validated IR expose the statement/trigger fields consumed
    here. A possible delay on any preceding path invalidates the proof.
    """
    if len(processes) != 2:
        return False
    signatures = []
    for process in processes:
        triggers = getattr(process, 'sensitivity', getattr(process, 'triggers', ()))
        if len(triggers) != 1:
            return False
        trigger = triggers[0]
        expression = getattr(trigger, 'expression', None)
        clock = getattr(expression, 'name', None) if expression is not None else trigger.symbol
        if clock is None or clock == symbol or trigger.edge not in ('posedge', 'negedge'):
            return False
        signatures.append((clock, trigger.edge))
        valid = True

        def visit(statements, delayed=False):
            nonlocal valid
            for statement in statements:
                kind = type(statement).__name__
                target = getattr(statement, 'target', None)
                name = getattr(target, 'name', getattr(target, 'symbol', None))
                if name == clock:
                    valid = False
                if name == symbol:
                    blocking = kind == 'IRBlockingAssignment' or (
                        kind == 'SyntaxAssignment' and statement.kind.value == 'blocking')
                    if delayed or not blocking or getattr(statement, 'delay', None) is not None:
                        valid = False
                if kind in ('SyntaxDelay', 'IRDelay', 'IRComputedDelay', 'IRDelayedUpdate'):
                    delayed = True
                    visit(getattr(statement, 'statements', ()), True)
                elif hasattr(statement, 'then_statements'):
                    delayed = (visit(statement.then_statements, delayed)
                               | visit(statement.else_statements, delayed))
                elif hasattr(statement, 'items'):
                    delayed = any([delayed, *(visit(item.statements, delayed) for item in statement.items)])
            return delayed

        visit(process.statements)
        if not valid:
            return False
    return signatures[0][0] == signatures[1][0] and signatures[0][1] != signatures[1][1]
