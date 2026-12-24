# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Compatibility entry point for deterministic event-only execution."""

from amsforge.frontend.source import SourceSpan
from amsforge.ir.model import IRModule
from amsforge.ir.validate import IRValidationError
from .event_session import EventRun, EventSession
from .event_values import EventExecutionError
from .scheduler import EventScheduler


def execute_event_ir(
    module: IRModule,
    max_events_per_tick: int = 10_000,
    until_tick: int | None = None,
) -> EventRun:
    """Execute event processes through an optional inclusive tick boundary."""
    if until_tick is not None and (type(until_tick) is not int or until_tick < 0):
        raise EventExecutionError("until_tick must be a nonnegative integer", module.span)
    if module.schema_version not in {"1.2", "1.3", "1.4", "1.5", "1.6", "1.7", "1.10", "1.11"}:
        span = module.analog_processes[0].span if module.analog_processes else module.span
        raise IRValidationError("event executor requires event IR", span)
    if until_tick is None and any(process.kind == "always" for process in module.event_processes):
        raise EventExecutionError("always processes require until_tick", module.span)
    session = EventSession(
        module,
        max_events_per_tick=max_events_per_tick,
        scheduler_factory=EventScheduler,
    )
    if until_tick is None:
        while session.next_time() is not None:
            next_tick = session.next_time()
            assert next_tick is not None
            session.run_through(next_tick)
    else:
        session.run_through(until_tick)
    return session.snapshot()
