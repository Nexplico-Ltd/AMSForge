# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Stable queue for exact physical-time event sessions."""

from dataclasses import dataclass, replace
from fractions import Fraction
import heapq

from .physical_time import normalize_time, time_record
from .scheduler import PHASE_RANK, SchedulingError


@dataclass(frozen=True, slots=True)
class PhysicalEvent:
    nominal_time: Fraction
    delta: int
    phase: str
    insertion_sequence: int
    event_id: str
    effective_time: Fraction | None = None

    @property
    def tick(self) -> Fraction:
        """Execution time alias shared with the event interpreter."""
        return self.nominal_time if self.effective_time is None else self.effective_time


class PhysicalScheduler:
    """Order nominal events while dispatching them at a resolved boundary."""

    def __init__(self, max_events_per_time: int = 10_000, *, trace_sink=None) -> None:
        if type(max_events_per_time) is not int or max_events_per_time <= 0:
            raise SchedulingError("max_events_per_time must be a positive integer")
        self.max_events_per_time = max_events_per_time
        self._queue: list[tuple[Fraction, int, int, int, PhysicalEvent]] = []
        self._sequence = 0
        self._current: PhysicalEvent | None = None
        self._trace: list[PhysicalEvent] = []
        self._trace_sink=trace_sink
        self._last_boundary: Fraction | None = None
        self._count_at_boundary = 0
        self._last_event_id: str | None = None

    def schedule(self, event_id: str, time: Fraction, phase: str = "active") -> PhysicalEvent:
        time = normalize_time(time)
        if not isinstance(event_id, str) or not event_id:
            raise SchedulingError("event_id must be a nonempty string")
        try:
            event_id.encode("utf-8")
        except UnicodeEncodeError as error:
            raise SchedulingError("event_id must be UTF-8 encodable") from error
        if phase not in PHASE_RANK:
            raise SchedulingError("unknown event phase")
        if self._current is not None:
            effective = self._current.effective_time
            assert effective is not None
            if time < effective:
                raise SchedulingError(f"cannot schedule at past time {time}")
            delta = 0
            if time == effective:
                delta = self._current.delta + (PHASE_RANK[phase] < PHASE_RANK[self._current.phase])
        else:
            delta = 0
        event = PhysicalEvent(time, delta, phase, self._sequence, event_id)
        heapq.heappush(self._queue, (time, delta, PHASE_RANK[phase], self._sequence, event))
        self._sequence += 1
        return event

    def schedule_next_delta(self, event_id: str, phase: str = "active") -> PhysicalEvent:
        if self._current is None or self._current.effective_time is None:
            raise SchedulingError("next-delta scheduling requires a dispatched event")
        if phase not in PHASE_RANK:
            raise SchedulingError("unknown event phase")
        self._validate_event_id(event_id)
        event = PhysicalEvent(
            self._current.nominal_time, self._current.delta + 1, phase,
            self._sequence, event_id,
        )
        heapq.heappush(self._queue, (
            event.nominal_time, event.delta, PHASE_RANK[phase], self._sequence, event,
        ))
        self._sequence += 1
        return event

    def schedule_current_bucket(self, event_id: str, phase: str) -> PhysicalEvent:
        """Schedule same-time work in the current event's nominal ordering bucket."""
        if self._current is None or self._current.effective_time is None:
            raise SchedulingError("same-time scheduling requires a dispatched event")
        if phase not in PHASE_RANK:
            raise SchedulingError("unknown event phase")
        self._validate_event_id(event_id)
        event = PhysicalEvent(
            self._current.nominal_time, self._current.delta, phase,
            self._sequence, event_id,
        )
        heapq.heappush(self._queue, (
            event.nominal_time, event.delta, PHASE_RANK[phase], self._sequence, event,
        ))
        self._sequence += 1
        return event

    @staticmethod
    def _validate_event_id(event_id: str) -> None:
        if not isinstance(event_id, str) or not event_id:
            raise SchedulingError("event_id must be a nonempty string")
        try:
            event_id.encode("utf-8")
        except UnicodeEncodeError as error:
            raise SchedulingError("event_id must be UTF-8 encodable") from error

    def peek_next_time(self) -> Fraction | None:
        return None if not self._queue else self._queue[0][0]

    def pop_at(
        self, boundary: Fraction, tolerance: Fraction, horizon: Fraction
    ) -> PhysicalEvent | None:
        boundary = normalize_time(boundary)
        tolerance = normalize_time(tolerance)
        horizon = normalize_time(horizon)
        if not self._queue or boundary > horizon:
            return None
        nominal, _, _, _, pending = self._queue[0]
        if nominal > horizon or nominal > boundary + tolerance:
            return None
        if boundary == self._last_boundary and self._count_at_boundary >= self.max_events_per_time:
            raise SchedulingError(
                f"dispatch limit exceeded at time {boundary}; last event {self._last_event_id}"
            )
        heapq.heappop(self._queue)
        self._count_at_boundary = self._count_at_boundary + 1 if boundary == self._last_boundary else 1
        self._last_boundary = boundary
        dispatched = replace(pending, effective_time=boundary)
        self._last_event_id = dispatched.event_id
        self._current = dispatched
        if self._trace_sink is None:self._trace.append(dispatched)
        else:self._trace_sink.append({"nominal_time":time_record(dispatched.nominal_time),
                                     "effective_time":time_record(boundary),"delta":dispatched.delta,
                                     "phase":dispatched.phase,"insertion_sequence":dispatched.insertion_sequence,
                                     "event_id":dispatched.event_id})
        return dispatched

    @property
    def current_event(self) -> PhysicalEvent | None:
        return self._current

    def prepare_external_commit(self, time: Fraction) -> PhysicalEvent:
        """Set the active scheduling context before boundary DES dispatch."""
        time = normalize_time(time)
        if self._current is not None and self._current.effective_time == time:
            delta = self._current.delta + 1
        else:
            delta = 0
        event = PhysicalEvent(time, delta, "active", self._sequence, "__bridge_commit__", time)
        self._sequence += 1
        self._current = event
        return event

    def trace(self) -> tuple[PhysicalEvent, ...]:
        return tuple(self._trace)
