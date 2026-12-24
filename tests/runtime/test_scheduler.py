# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import json

import pytest

from amsforge.runtime import EventScheduler, SchedulingError


def test_queue_orders_ticks_phases_and_duplicate_ids():
    scheduler = EventScheduler()
    scheduler.schedule("same", 5, "nonblocking-update")
    scheduler.schedule("same", 5)
    scheduler.schedule("same", 5)
    scheduler.schedule("early", 2)
    assert scheduler.peek_next_time() == 2
    assert scheduler.peek_next_time() == 2
    assert [
        (e.tick, e.phase, e.insertion_sequence, e.event_id)
        for e in (
            scheduler.pop_next(),
            scheduler.pop_next(),
            scheduler.pop_next(),
            scheduler.pop_next(),
        )
    ] == [
        (2, "active", 3, "early"),
        (5, "active", 1, "same"),
        (5, "active", 2, "same"),
        (5, "nonblocking-update", 0, "same"),
    ]
    assert scheduler.peek_next_time() is None
    assert scheduler.pop_next() is None


def test_trace_is_stable_utf8_ndjson():
    def run():
        scheduler = EventScheduler()
        scheduler.schedule("Δ", 0)
        scheduler.pop_next()
        return scheduler.trace_bytes()

    first = run()
    assert first == run()
    assert first == (
        b'{"tick":0,"delta":0,"phase":"active","insertion_sequence":0,'
        b'"event_id":"\xce\x94"}\n'
    )
    assert json.loads(first.decode("utf-8"))["event_id"] == "Δ"
    assert EventScheduler().trace_bytes() == b""


def test_same_time_phase_promotion_and_future_tick_reset():
    scheduler = EventScheduler()
    scheduler.schedule("active-0", 4)
    scheduler.schedule("nba-0", 4, "nonblocking-update")
    assert scheduler.pop_next().event_id == "active-0"
    same = scheduler.schedule("active-1", 4)
    assert same.delta == 0
    assert scheduler.pop_next().event_id == "active-1"
    assert scheduler.pop_next().event_id == "nba-0"
    pending = scheduler.schedule("nba-1", 4, "nonblocking-update")
    promoted = scheduler.schedule("active-2", 4)
    future = scheduler.schedule("future", 5)
    assert (pending.delta, promoted.delta, future.delta) == (0, 1, 0)
    assert scheduler.pop_next().event_id == "nba-1"
    assert scheduler.pop_next().event_id == "active-2"
    assert scheduler.pop_next().event_id == "future"


def test_current_tick_after_queue_drains_keeps_dispatch_position():
    scheduler = EventScheduler()
    scheduler.schedule("nba", 2, "nonblocking-update")
    assert scheduler.pop_next().event_id == "nba"
    assert scheduler.pop_next() is None
    assert scheduler.schedule("later-active", 2).delta == 1
    assert scheduler.pop_next().delta == 1


@pytest.mark.parametrize(
    ("event_id", "tick", "phase"),
    [
        ("x", True, "active"),
        ("x", 1.0, "active"),
        ("x", -1, "active"),
        ("x", 0, "other"),
        ("", 0, "active"),
        (42, 0, "active"),
    ],
)
def test_invalid_schedule_leaves_queue_sequence_and_trace_unchanged(
    event_id, tick, phase
):
    scheduler = EventScheduler()
    with pytest.raises(SchedulingError):
        scheduler.schedule(event_id, tick, phase)
    assert scheduler.peek_next_time() is None
    assert scheduler.trace_bytes() == b""
    assert scheduler.schedule("ok", 0).insertion_sequence == 0


def test_past_tick_fails_without_changing_pending_work():
    scheduler = EventScheduler()
    scheduler.schedule("first", 3)
    scheduler.pop_next()
    scheduler.schedule("pending", 4)
    before = scheduler.trace_bytes()
    with pytest.raises(SchedulingError, match="past tick"):
        scheduler.schedule("bad", 2)
    assert scheduler.peek_next_time() == 4
    assert scheduler.trace_bytes() == before
    assert scheduler.schedule("next", 4).insertion_sequence == 2


def test_unencodable_event_id_rejection_preserves_dispatch_state():
    scheduler = EventScheduler()
    scheduler.schedule("dispatched", 4, "nonblocking-update")
    assert scheduler.pop_next().event_id == "dispatched"
    scheduler.schedule("pending", 4, "nonblocking-update")
    before = scheduler.trace_bytes()

    with pytest.raises(SchedulingError, match="UTF-8"):
        scheduler.schedule(json.loads('"\\ud800"'), 4)

    assert scheduler.peek_next_time() == 4
    assert scheduler.trace_bytes() == before
    next_event = scheduler.schedule("next", 4)
    assert (next_event.delta, next_event.insertion_sequence) == (1, 2)
    assert scheduler.pop_next().event_id == "pending"
    assert scheduler.pop_next().event_id == "next"


@pytest.mark.parametrize("limit", [0, -1, True, 1.5])
def test_invalid_dispatch_limit_is_rejected(limit):
    with pytest.raises(SchedulingError, match="positive integer"):
        EventScheduler(max_events_per_tick=limit)


def test_dispatch_limit_preserves_next_event_and_trace():
    scheduler = EventScheduler(max_events_per_tick=1)
    scheduler.schedule("first", 4)
    scheduler.schedule("pending", 4)
    assert scheduler.pop_next().event_id == "first"
    before = scheduler.trace_bytes()
    with pytest.raises(SchedulingError, match="tick 4.*first"):
        scheduler.pop_next()
    assert scheduler.peek_next_time() == 4
    assert scheduler.trace_bytes() == before


def test_dispatch_limit_resets_at_next_tick():
    scheduler = EventScheduler(max_events_per_tick=1)
    scheduler.schedule("first", 4)
    scheduler.schedule("next", 5)
    assert scheduler.pop_next().event_id == "first"
    assert scheduler.pop_next().event_id == "next"
    assert scheduler.pop_next() is None
