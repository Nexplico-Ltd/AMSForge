# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Checked integer tick expressions and captured event timing."""
from amsforge.ir.model import IRExpr, IRDeclaration
from amsforge.runtime.event_values import EventExecutionError, evaluate_expression


def evaluate_delay(expr: IRExpr, state: dict[str,int|float|None], declarations: dict[str,IRDeclaration]) -> int:
    value=evaluate_expression(expr,state,declarations,extended=True)
    if type(value) is not int or value<0:
        raise EventExecutionError('computed delay must be a nonnegative integer',expr.span)
    return value


def schedule_captured_update(scheduler, event, update_id: str, ticks: int, tick_period=None) -> None:
    """Queue transport updates without suspending their source process."""
    if ticks == 0 and tick_period is not None:
        scheduler.schedule_current_bucket(update_id,"nonblocking-update")
    else:
        delay = ticks if tick_period is None else ticks*tick_period
        scheduler.schedule(update_id,event.tick+delay,"nonblocking-update")
