# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Persistent event interpreter sessions with deterministic snapshots."""

from __future__ import annotations
from amsforge.performance.collect import measured

from dataclasses import dataclass, replace
from fractions import Fraction
import json

from amsforge.frontend.source import SourceSpan
from amsforge.ir.model import (
    IRBlockingAssignment, IRDelay, IREventCase, IREventIf, IREventProcess,
    IRModule, IRNonblockingAssignment,
)
from amsforge.ir.validate import IRValidationError, validate_ir

from amsforge.ir.extended import IRComputedDelay, IRDelayedUpdate
from .event_timing import evaluate_delay, schedule_captured_update

from .event_values import (
    EventExecutionError, convert_for_target, evaluate_condition,
    evaluate_expression, initialize_state, prepare_case_labels,
)
from .scheduler import EventScheduler, ScheduledEvent, SchedulingError
from .physical_scheduler import PhysicalEvent, PhysicalScheduler
from .physical_time import CosimConfig, time_record
from .observation import EventCommit


@dataclass(frozen=True, slots=True)
class EventRun:
    state_json: str
    events_ndjson: bytes
    assignments_ndjson: bytes


@dataclass(frozen=True, slots=True)
class PendingUpdate:
    process_id: str
    statement_id: str
    target: str
    value: int | float
    span: SourceSpan


@dataclass(slots=True)
class _Frame:
    statements: tuple
    index: int = 0


def _canonical_json(value: object) -> str:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )


def _walk_statements(statements: tuple):
    for statement in statements:
        yield statement
        if isinstance(statement, IREventIf):
            yield from _walk_statements(statement.then_statements)
            yield from _walk_statements(statement.else_statements)
        elif isinstance(statement, IREventCase):
            for item in statement.items:
                yield from _walk_statements(item.statements)


class EventSession:
    """Own the mutable state of one resumable event-only IR execution."""

    def __init__(
        self,
        module: IRModule,
        *,
        max_events_per_tick: int = 10_000,
        scheduler_factory=EventScheduler,
        cosim_config: CosimConfig | None = None,
        external_symbols: tuple[str, ...] = (),
        event_sink=None,
        assignment_sink=None,
        on_commit=None,
    ) -> None:
        validate_ir(module)
        if module.schema_version not in {"1.2", "1.3", "1.4", "1.5", "1.6", "1.7", "1.10", "1.11", "1.12"}:
            span = module.analog_processes[0].span if module.analog_processes else module.span
            raise IRValidationError("event executor requires event IR", span)
        if type(max_events_per_tick) is not int or max_events_per_tick <= 0:
            raise EventExecutionError("max_events_per_tick must be a positive integer", module.span)
        self.module = module
        self.declarations = {item.name: item for item in module.declarations}
        self.state = initialize_state(module)
        self.case_labels = prepare_case_labels(module, self.state, self.declarations)
        self.cosim_config = cosim_config
        self.physical = cosim_config is not None
        if module.cross_events and not self.physical:
            raise EventExecutionError("source cross requires an analog session",module.span)
        self.external_symbols = frozenset(external_symbols)
        if self.physical:
            if module.schema_version not in {"1.7","1.10","1.11","1.12"}:
                raise EventExecutionError("co-simulation requires event IR schema 1.7", module.span)
            if type(external_symbols) is not tuple:
                raise EventExecutionError("external_symbols must be a tuple", module.span)
            self._validate_external_symbols(external_symbols)
            self.scheduler = PhysicalScheduler(cosim_config.max_events_per_time,trace_sink=event_sink)
        else:
            self.scheduler = scheduler_factory(max_events_per_tick=max_events_per_tick, **({"trace_sink":event_sink} if event_sink is not None else {}))
        self.processes = {process.id: (replace(process,trigger=process.triggers[0])
                          if process.triggers else process) for process in module.event_processes}
        self.loop_start_times = {process.id: Fraction(0) if self.physical else 0 for process in module.event_processes}
        self.frames = {
            process.id: ([] if process.trigger is not None or process.kind=="cross" else [_Frame(process.statements)])
            for process in self.processes.values()
        }
        self._cross_activations = {}
        self._cross_seen = set()
        self.pending_updates: dict[str, PendingUpdate] = {}
        self._update_sequence = 0
        self.subscribers: dict[str, list[IREventProcess]] = {}
        self.edge_state: dict[str, str] = {}
        for process in self.processes.values():
            if process.trigger is not None:
                for symbol in dict.fromkeys(t.symbol for t in _triggers(process)):
                    self.subscribers.setdefault(symbol, []).append(process)
                self.edge_state[process.id] = "waiting"
        for symbol in self.subscribers:
            if self.state[symbol] is not None and self.state[symbol] not in (0,1):
                raise EventExecutionError("watched variable must be binary 0 or 1",self.declarations[symbol].span)
        for process in self.processes.values():
            if process.trigger is None and process.kind != "cross":
                try:
                    self.scheduler.schedule(process.id, Fraction(0) if self.physical else 0, "active")
                except SchedulingError as error:
                    raise EventExecutionError(str(error), process.span) from error
        self.records = assignment_sink if assignment_sink is not None else []
        if on_commit is not None and not callable(on_commit):
            raise ValueError('on_commit must be callable')
        self._on_commit = on_commit
        self._commit_sequence = 0
        self._streamed_assignments=assignment_sink is not None
        self.last_tick = 0
        self.horizon = -1
        self.terminal = False
        self._external_baselines_closed = False
        self.current_time = Fraction(0) if self.physical else 0
        self.external_updates: dict[str, tuple[str, str, int, SourceSpan | None]] = {}

    def activate_cross(self, body_id: str, *, time: Fraction, monitor_id: str, observation_id: int) -> None:
        descriptor = next((c for c in self.module.cross_events if c.id == monitor_id), None)
        if (self.terminal or not self.physical or not isinstance(time, Fraction) or time <= 0
                or time < self.current_time or time > self.cosim_config.until_seconds
                or descriptor is None or descriptor.body_id != body_id
                or type(observation_id) is not int or observation_id <= 0):
            raise EventExecutionError("invalid source cross activation", descriptor.span if descriptor else self.module.span)
        identity = (monitor_id, observation_id)
        if identity in self._cross_seen:
            raise EventExecutionError("duplicate source cross activation", descriptor.span)
        event_id = f"cross:{len(monitor_id)}:{monitor_id}:{observation_id}"
        self.scheduler.schedule(event_id, time, "active")
        self._cross_activations[event_id] = body_id
        self._cross_seen.add(identity)

    @classmethod
    def for_cosimulation(
        cls, module: IRModule, config: CosimConfig, external_symbols: tuple[str, ...],
        *, event_sink=None, assignment_sink=None, on_commit=None,
    ) -> EventSession:
        return cls(module, cosim_config=config, external_symbols=external_symbols,event_sink=event_sink,assignment_sink=assignment_sink,on_commit=on_commit)

    def _observe_commit(self, commit: EventCommit) -> None:
        if self._on_commit is not None:
            self._on_commit(replace(commit, sequence=self._commit_sequence))
            self._commit_sequence += 1

    def _validate_external_symbols(self, symbols: tuple[str, ...]) -> None:
        if len(set(symbols)) != len(symbols):
            raise EventExecutionError("external_symbols contains duplicates", self.module.span)
        for symbol in symbols:
            declaration = self.declarations.get(symbol)
            if declaration is None or declaration.kind != "variable" or declaration.value_type.value not in ({"integer","real"} if self.module.schema_version in {"1.10","1.11","1.12"} else {"integer"}):
                raise EventExecutionError(f"external input {symbol} must be a mutable integer", self.module.span)
            if declaration.initializer is not None:
                raise EventExecutionError("external input cannot have an initializer",declaration.span)
            for process in self.module.event_processes:
                if any(isinstance(statement, (IRBlockingAssignment, IRNonblockingAssignment, IRDelayedUpdate)) and statement.target.symbol == symbol
                       for statement in _walk_statements(process.statements)):
                    raise EventExecutionError(f"external input {symbol} has a source-process writer", declaration.span)

    def close(self) -> None:
        """Prevent further execution after coordinator or consumer failure."""
        self.terminal = True

    def next_time(self) -> int | Fraction | None:
        if self.physical:
            return self.scheduler.peek_next_time()
        pending = self.scheduler.peek_next_event()
        return None if pending is None else pending.tick

    @measured('execution')
    def run_through(self, until_tick: int) -> None:
        if self.physical:
            raise EventExecutionError("integer run_through cannot be used in physical mode", self.module.span)
        if self.terminal:
            raise EventExecutionError("event session is terminal", self.module.span)
        if type(until_tick) is not int or until_tick < 0:
            raise EventExecutionError("until_tick must be a nonnegative integer", self.module.span)
        if until_tick < self.horizon:
            raise EventExecutionError("event session horizon cannot move backwards", self.module.span)
        if any(process.kind == "always" for process in self.module.event_processes) and until_tick is None:
            raise EventExecutionError("always processes require until_tick", self.module.span)
        self.horizon = until_tick
        try:
            while True:
                pending = self.scheduler.peek_next_event()
                if pending is None or pending.tick > until_tick:
                    break
                try:
                    event = self.scheduler.pop_next()
                except SchedulingError as error:
                    raise EventExecutionError(str(error), self._pending_span(pending)) from error
                if event is not None:
                    self.last_tick = event.tick
                    self._dispatch(event)
        except Exception:
            self.terminal = True
            raise

    def commit_external(
        self, symbol: str, value: int, *, time: Fraction, bridge_id: str,
        span: SourceSpan | None = None,
    ) -> None:
        self.commit_external_batch(((symbol, value, bridge_id, span),), time=time)

    def commit_external_batch(
        self,
        updates: tuple[tuple[str, int, str, SourceSpan | None], ...],
        *, time: Fraction,
    ) -> None:
        """Commit one adapter notification batch at a shared delta context."""
        if not self.physical:
            raise EventExecutionError("external input requires physical mode", self.module.span)
        if self.terminal:
            raise EventExecutionError("event session is terminal", self.module.span)
        if not isinstance(time, Fraction) or time < self.current_time or time > self.cosim_config.until_seconds:
            raise EventExecutionError("external input time must be monotonic and within horizon", self.module.span)
        for symbol, value, _, span in updates:
            if symbol not in self.external_symbols:
                raise EventExecutionError(f"unregistered external input {symbol}", span or self.module.span)
            if type(value) is not int or value not in (0, 1):
                raise EventExecutionError(f"external input {symbol} must be binary 0 or 1", span or self.module.span)
        self.current_time = time
        self._external_baselines_closed = True
        event = self.scheduler.prepare_external_commit(time) if updates else None
        try:
            for symbol, value, bridge_id, span in updates:
                assert event is not None
                _commit_value(
                    symbol, value, f"bridge:{bridge_id}", f"bridge:{bridge_id}",
                    span or self.module.span, event, self.state, self.subscribers,
                    self.edge_state, self.scheduler, self.records, bridge_id=bridge_id, extended=self.module.schema_version in {"1.10","1.11","1.12"},
                    on_commit=self._observe_commit if self._on_commit is not None else None,
                )
        except Exception:
            self.terminal = True
            raise

    def initialize_external(
        self, symbol: str, value: int, *, bridge_id: str, time: Fraction = Fraction(0),
        span: SourceSpan | None = None,
    ) -> None:
        """Establish the initial bridge baseline before time-zero dispatch."""
        if self.terminal:
            raise EventExecutionError("event session is terminal", span or self.module.span)
        if not self.physical or self._external_baselines_closed or self.scheduler.trace():
            raise EventExecutionError("external baseline must precede physical dispatch", span or self.module.span)
        if time != 0 or symbol not in self.external_symbols:
            raise EventExecutionError("external baseline has invalid time or symbol", span or self.module.span)
        if type(value) is not int or value not in (0, 1):
            raise EventExecutionError(f"external input {symbol} must be binary 0 or 1", span or self.module.span)
        self.state[symbol] = value
        self.records.append({
            "tick": Fraction(0), "process_id": f"bridge:{bridge_id}",
            "statement_id": "baseline", "target": symbol, "value": value,
            "bridge_id": bridge_id,
        })
        try:
            self._observe_commit(EventCommit(symbol, value, time, 0, process_id=f'bridge:{bridge_id}',
                                            statement_id='baseline', bridge_id=bridge_id))
        except Exception:
            self.terminal = True
            raise

    def commit_sampled_real(self, updates, *, time: Fraction) -> None:
        """Commit a validated held observation without notifying edge subscribers."""
        import math
        if not self.physical or self.terminal or not isinstance(time,Fraction) or time<self.current_time or time>self.cosim_config.until_seconds:
            raise EventExecutionError("invalid sampled-real commit boundary",self.module.span)
        for symbol,value,bridge_id,span in updates:
            declaration=self.declarations.get(symbol)
            if symbol not in self.external_symbols or declaration.value_type.value!='real' or type(value) is not float or not math.isfinite(value):
                raise EventExecutionError("unregistered or invalid real sample",span or self.module.span)
        for symbol,value,bridge_id,span in updates:
            self.state[symbol]=value
            self.records.append({"tick":time,"process_id":f"bridge:{bridge_id}","statement_id":"sampled-real",
                                 "target":symbol,"value":value,"bridge_id":bridge_id})
            try:
                self._observe_commit(EventCommit(symbol, value, time, 0, process_id=f'bridge:{bridge_id}',
                                                statement_id='sampled-real', bridge_id=bridge_id))
            except Exception:
                self.terminal = True
                raise
        self.current_time=time

    def drain_at(self, time: Fraction) -> None:
        if not self.physical:
            raise EventExecutionError("physical drain requires physical mode", self.module.span)
        if self.terminal:
            raise EventExecutionError("event session is terminal", self.module.span)
        if not isinstance(time, Fraction) or time < self.current_time or time > self.cosim_config.until_seconds:
            raise EventExecutionError("physical boundary is invalid or outside horizon", self.module.span)
        self._external_baselines_closed = True
        self.current_time = time
        try:
            while True:
                event = self.scheduler.pop_at(
                    time, self.cosim_config.event_time_tolerance_seconds,
                    self.cosim_config.until_seconds,
                )
                if event is None:
                    break
                self.last_tick = event.tick
                self._dispatch(event)
        except Exception:
            self.terminal = True
            raise

    def physical_trace_bytes(self) -> tuple[bytes, bytes]:
        if not self.physical:
            raise EventExecutionError("physical traces require physical mode", self.module.span)
        event_lines = []
        for event in self.scheduler.trace():
            event_lines.append(_canonical_json({
                "nominal_time": time_record(event.nominal_time),
                "effective_time": time_record(event.effective_time or Fraction(0)),
                "delta": event.delta,
                "phase": event.phase,
                "insertion_sequence": event.insertion_sequence,
                "event_id": event.event_id,
            }) + "\n")
        assignment_lines = []
        for record in (() if self._streamed_assignments else self.records):
            assignment_lines.append(_canonical_json({
                **{key: (time_record(value) if isinstance(value, Fraction) else value)
                   for key, value in record.items() if key != "tick"},
                "time": time_record(record["tick"] if isinstance(record["tick"], Fraction) else Fraction(record["tick"])),
            }) + "\n")
        return "".join(event_lines).encode("utf-8"), "".join(assignment_lines).encode("utf-8")

    def _pending_span(self, pending: ScheduledEvent) -> SourceSpan:
        if pending.event_id in self.pending_updates:
            return self.pending_updates[pending.event_id].span
        process = self.processes.get(self._cross_activations.get(pending.event_id, pending.event_id))
        if process is None:
            return self.module.span
        stack = self.frames[process.id]
        while stack and stack[-1].index >= len(stack[-1].statements):
            stack.pop()
        if stack and self.module.schema_version in {"1.3", "1.4", "1.5", "1.6", "1.7"}:
            return stack[-1].statements[stack[-1].index].span
        return process.span

    @measured('des.dispatch')
    def _dispatch(self, event: ScheduledEvent) -> None:
        if event.event_id in self.external_updates:
            symbol, bridge_id, value, span = self.external_updates.pop(event.event_id)
            try:
                _commit_value(
                    symbol, value, f"bridge:{bridge_id}",
                    event.event_id, span or self.module.span, event, self.state,
                    self.subscribers, self.edge_state, self.scheduler, self.records,
                    bridge_id=bridge_id, extended=self.module.schema_version in {"1.10","1.11","1.12"},
                    on_commit=self._observe_commit if self._on_commit is not None else None,
                )
            except Exception:
                self.terminal = True
                raise
            return
        if event.event_id in self.pending_updates:
            update = self.pending_updates.pop(event.event_id)
            _commit_value(
                update.target, update.value, update.process_id, update.statement_id,
                update.span, event, self.state, self.subscribers, self.edge_state,
                self.scheduler, self.records, extended=self.module.schema_version in {"1.10","1.11","1.12"},
                on_commit=self._observe_commit if self._on_commit is not None else None,
            )
            return
        body_id = self._cross_activations.pop(event.event_id, None)
        process = self.processes[body_id or event.event_id]
        if body_id is not None:
            self.frames[body_id] = [_Frame(process.statements)]
        new_edge_activation = process.trigger is not None and self.edge_state[process.id] == "queued"
        if process.trigger is not None and new_edge_activation:
            self.edge_state[process.id] = "running"
        stack = self.frames[process.id]
        while True:
            while stack and stack[-1].index >= len(stack[-1].statements):
                stack.pop()
            if not stack:
                if process.kind != "always":
                    break
                if process.trigger is not None:
                    if new_edge_activation:
                        stack.append(_Frame(process.statements))
                        new_edge_activation = False
                        continue
                    if self.edge_state[process.id] == "running-pending":
                        self.edge_state[process.id] = "queued"
                        self.scheduler.schedule_next_delta(process.id)
                    else:
                        self.edge_state[process.id] = "waiting"
                    break
                if self.module.schema_version in {'1.10','1.11','1.12'}:
                    if event.tick<=self.loop_start_times[process.id]:
                        raise EventExecutionError('always iteration requires positive time progress',process.span)
                    self.loop_start_times[process.id]=event.tick
                stack.append(_Frame(process.statements))
            frame = stack[-1]
            statement = frame.statements[frame.index]
            frame.index += 1
            if isinstance(statement, (IRDelay,IRComputedDelay)):
                ticks=statement.ticks if isinstance(statement,IRDelay) else evaluate_delay(statement.ticks_expr,self.state,self.declarations)
                try:
                    if ticks == 0:
                        self.scheduler.schedule_next_delta(process.id)
                    else:
                        delay = ticks * self.cosim_config.tick_period_seconds if self.physical else ticks
                        self.scheduler.schedule(process.id, event.tick + delay, "active")
                except SchedulingError as error:
                    raise EventExecutionError(str(error), statement.span) from error
                break
            if isinstance(statement, IREventIf):
                selected = statement.then_statements if evaluate_condition(
                    statement.condition, self.state, self.declarations, extended=self.module.schema_version in {"1.10","1.11","1.12"},
                ) else statement.else_statements
                if selected:
                    stack.append(_Frame(selected))
                continue
            if isinstance(statement, IREventCase):
                selector = evaluate_expression(statement.selector, self.state, self.declarations, extended=self.module.schema_version in {"1.10","1.11","1.12"})
                default_statements = ()
                selected = ()
                for item, labels in zip(statement.items, self.case_labels[statement.id]):
                    if labels is None:
                        default_statements = item.statements
                    elif selector in labels:
                        selected = item.statements
                        break
                else:
                    selected = default_statements
                if selected:
                    stack.append(_Frame(selected))
                continue
            target = statement.target.symbol
            declaration = self.declarations[target]
            value = evaluate_expression(statement.value, self.state, self.declarations, extended=self.module.schema_version in {"1.10","1.11","1.12"})
            converted = convert_for_target(value, declaration, statement.value.span)
            if isinstance(statement, IRDelayedUpdate):
                ticks = evaluate_delay(statement.ticks_expr,self.state,self.declarations)
                update_id = f"captured:{self._update_sequence}"
                self._update_sequence += 1
                try:
                    schedule_captured_update(self.scheduler,event,update_id,ticks,
                                             self.cosim_config.tick_period_seconds if self.physical else None)
                except SchedulingError as error:
                    raise EventExecutionError(str(error),statement.span) from error
                self.pending_updates[update_id] = PendingUpdate(process.id,statement.id,target,converted,statement.span)
                continue
            if isinstance(statement, IRNonblockingAssignment):
                try:
                    if self.physical:
                        self.scheduler.schedule_current_bucket(statement.id, "nonblocking-update")
                    else:
                        self.scheduler.schedule(statement.id, event.tick, "nonblocking-update")
                except SchedulingError as error:
                    raise EventExecutionError(str(error), statement.span) from error
                self.pending_updates[statement.id] = PendingUpdate(
                    process.id, statement.id, target, converted, statement.span,
                )
                continue
            _commit_value(
                target, converted, event.event_id, statement.id, statement.span,
                event, self.state, self.subscribers, self.edge_state,
                self.scheduler, self.records, extended=self.module.schema_version in {"1.10","1.11","1.12"},
                on_commit=self._observe_commit if self._on_commit is not None else None,
            )

    def snapshot(self) -> EventRun:
        state_json = _canonical_json({
            "schema_version": "1.0",
            "module": self.module.name,
            "tick": self.last_tick,
            "declarations": [
                {
                    "name": declaration.name,
                    "kind": declaration.kind,
                    "value_type": declaration.value_type.value,
                    "initialized": self.state[declaration.name] is not None,
                    "value": self.state[declaration.name],
                }
                for declaration in self.module.declarations
            ],
        }) + "\n"
        assignments = "".join(_canonical_json(record) + "\n" for record in (() if self._streamed_assignments else self.records)).encode("utf-8")
        return EventRun(state_json, self.scheduler.trace_bytes(), assignments)


def _commit_value(
    target: str,
    value: int | float,
    process_id: str,
    statement_id: str,
    span: SourceSpan,
    event: ScheduledEvent,
    state: dict[str, int | float | None],
    subscribers: dict[str, list[IREventProcess]],
    edge_state: dict[str, str],
    scheduler: EventScheduler,
    records: list[dict[str, object]],
    *,
    bridge_id: str | None = None,
    extended: bool = False,
    on_commit=None,
) -> None:
    if target in subscribers and (type(value) is not int or value not in (0, 1)):
        raise EventExecutionError(f"watched variable {target} must be assigned binary 0 or 1", span)
    old_value = state[target]
    state[target] = value
    record = {
        "tick": event.tick,
        "delta": event.delta,
        "process_id": process_id,
        "statement_id": statement_id,
        "target": target,
        "value": value,
    }
    if bridge_id is not None:
        record["bridge_id"] = bridge_id
    if isinstance(event, PhysicalEvent):
        record["nominal_time"] = event.nominal_time
        record["effective_time"] = event.effective_time
    records.append(record)
    if on_commit is not None:
        on_commit(EventCommit(target, value, event.tick, 0, event.delta, event.phase,
                              process_id, statement_id, bridge_id, event.insertion_sequence,
                              event.nominal_time if isinstance(event, PhysicalEvent) else None))
    if old_value is None or old_value == value:
        return
    edge = "posedge" if old_value == 0 and value == 1 else "negedge"
    for process in subscribers.get(target, ()):
        if not any(t.symbol==target and t.edge in (edge,"change") for t in _triggers(process)):
            continue
        status = edge_state[process.id]
        if status in ("running","running-pending"):
            if extended:
                edge_state[process.id] = "running-pending"
            continue
        if status != "waiting":
            continue
        edge_state[process.id] = "queued"
        try:
            if isinstance(event, PhysicalEvent):
                if event.phase == "nonblocking-update":
                    scheduler.schedule_next_delta(process.id, "active")
                else:
                    scheduler.schedule_current_bucket(process.id, "active")
            else:
                scheduler.schedule(process.id, event.tick, "active")
        except SchedulingError as error:
            edge_state[process.id] = "waiting"
            raise EventExecutionError(str(error), process.trigger.span) from error


def _triggers(process):
    return process.triggers or (() if process.trigger is None else (process.trigger,))
