# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Deterministic event-only scheduling."""

from dataclasses import dataclass
import heapq
import json


PHASE_RANK = {"active": 0, "nonblocking-update": 1}


@dataclass(frozen=True, slots=True)
class ScheduledEvent:
    tick: int
    delta: int
    phase: str
    insertion_sequence: int
    event_id: str


class SchedulingError(ValueError):
    """Invalid scheduling request or bounded-dispatch failure."""


class EventScheduler:
    def __init__(self, max_events_per_tick: int = 10_000, *, trace_sink=None) -> None:
        if type(max_events_per_tick) is not int or max_events_per_tick <= 0:
            raise SchedulingError("max_events_per_tick must be a positive integer")
        self.max_events_per_tick = max_events_per_tick
        self._queue: list[tuple[int, int, int, int, ScheduledEvent]] = []
        self._next_sequence = 0
        self._current: ScheduledEvent | None = None
        self._trace: list[ScheduledEvent] = []
        self._trace_sink=trace_sink
        self._last_tick: int | None = None
        self._count_at_tick = 0
        self._last_event_id: str | None = None

    def schedule(
        self, event_id: str, tick: int, phase: str = "active"
    ) -> ScheduledEvent:
        if type(tick) is not int or tick < 0:
            raise SchedulingError("tick must be a nonnegative integer")
        self._validate_event_id_phase(event_id, phase)
        current = self._current
        if current is not None and tick < current.tick:
            raise SchedulingError(f"cannot schedule at past tick {tick}")
        delta = 0
        if current is not None and tick == current.tick:
            delta = current.delta + (
                PHASE_RANK[phase] < PHASE_RANK[current.phase]
            )
        event = ScheduledEvent(
            tick, delta, phase, self._next_sequence, event_id
        )
        heapq.heappush(
            self._queue,
            (
                tick,
                event.delta,
                PHASE_RANK[phase],
                event.insertion_sequence,
                event,
            ),
        )
        self._next_sequence += 1
        return event

    @staticmethod
    def _validate_event_id_phase(event_id: str, phase: str) -> None:
        if not isinstance(phase, str) or phase not in PHASE_RANK:
            raise SchedulingError("unknown event phase")
        if not isinstance(event_id, str) or not event_id:
            raise SchedulingError("event_id must be a nonempty string")
        try:
            event_id.encode("utf-8")
        except UnicodeEncodeError as exc:
            raise SchedulingError("event_id must be UTF-8 encodable") from exc

    def schedule_next_delta(self, event_id: str, phase: str = "active") -> ScheduledEvent:
        current = self._current
        if current is None:
            raise SchedulingError("next-delta scheduling requires a dispatched event")
        self._validate_event_id_phase(event_id, phase)
        event = ScheduledEvent(current.tick, current.delta + 1, phase,
                               self._next_sequence, event_id)
        heapq.heappush(self._queue, (event.tick, event.delta, PHASE_RANK[phase],
                                     event.insertion_sequence, event))
        self._next_sequence += 1
        return event

    def peek_next_event(self) -> ScheduledEvent | None:
        return self._queue[0][-1] if self._queue else None

    def peek_next_time(self) -> int | None:
        return self._queue[0][0] if self._queue else None

    def pop_next(self) -> ScheduledEvent | None:
        if not self._queue:
            return None
        next_event = self._queue[0][-1]
        count = self._count_at_tick if next_event.tick == self._last_tick else 0
        if count >= self.max_events_per_tick:
            raise SchedulingError(
                f"dispatch limit exceeded at tick {next_event.tick}; "
                f"last event {self._last_event_id}"
            )
        event = heapq.heappop(self._queue)[-1]
        self._last_tick = event.tick
        self._count_at_tick = count + 1
        self._last_event_id = event.event_id
        self._current = event
        if self._trace_sink is None:self._trace.append(event)
        else:self._trace_sink.append({"tick":event.tick,"delta":event.delta,"phase":event.phase,
                                     "insertion_sequence":event.insertion_sequence,"event_id":event.event_id})
        return event

    def trace_bytes(self) -> bytes:
        lines = (
            json.dumps(
                {
                    "tick": event.tick,
                    "delta": event.delta,
                    "phase": event.phase,
                    "insertion_sequence": event.insertion_sequence,
                    "event_id": event.event_id,
                },
                ensure_ascii=False,
                separators=(",", ":"),
            )
            for event in self._trace
        )
        return "".join(line + "\n" for line in lines).encode("utf-8")
