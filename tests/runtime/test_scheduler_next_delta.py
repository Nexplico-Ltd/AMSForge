# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import pytest

from amsforge.runtime.scheduler import EventScheduler, SchedulingError


def test_next_delta_preserves_pending_delta_zero_order():
    scheduler = EventScheduler()
    scheduler.schedule("start", 4)
    scheduler.schedule("peer", 4)
    assert scheduler.pop_next().event_id == "start"
    continuation = scheduler.schedule_next_delta("resume")
    assert (continuation.tick, continuation.delta, continuation.phase) == (4, 1, "active")
    assert scheduler.pop_next().event_id == "peer"
    assert scheduler.pop_next().event_id == "resume"
    assert scheduler.schedule_next_delta("again").delta == 2


@pytest.mark.parametrize("event_id", ["", 3, "\ud800"])
def test_next_delta_invalid_id_does_not_mutate_queue(event_id):
    scheduler = EventScheduler()
    scheduler.schedule("start", 0)
    scheduler.pop_next()
    sequence = scheduler._next_sequence
    trace = scheduler.trace_bytes()
    with pytest.raises(SchedulingError):
        scheduler.schedule_next_delta(event_id)
    assert scheduler._next_sequence == sequence
    assert scheduler.trace_bytes() == trace
    assert scheduler.peek_next_time() is None


def test_next_delta_requires_current_event():
    scheduler = EventScheduler()
    with pytest.raises(SchedulingError):
        scheduler.schedule_next_delta("resume")
