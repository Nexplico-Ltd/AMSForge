# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.

from fractions import Fraction

from amsforge.runtime.physical_scheduler import PhysicalScheduler


def test_queue_orders_nominal_time_and_promotes_delta_after_nba():
    queue = PhysicalScheduler(max_events_per_time=10)
    queue.schedule("nba", Fraction(5), "nonblocking-update")
    queue.schedule("active", Fraction(5))
    first = queue.pop_at(Fraction(5), Fraction(0), Fraction(10))
    assert (first.event_id, first.delta, first.effective_time) == ("active", 0, Fraction(5))
    second = queue.pop_at(Fraction(5), Fraction(0), Fraction(10))
    assert (second.event_id, second.delta) == ("nba", 0)
    promoted = queue.schedule("active-next", Fraction(5))
    assert promoted.delta == 1
    assert queue.pop_at(Fraction(5), Fraction(0), Fraction(10)).delta == 1


def test_tolerance_includes_edge_without_transitive_chaining_or_horizon_leak():
    queue = PhysicalScheduler(max_events_per_time=10)
    queue.schedule("at-five", Fraction(5))
    queue.schedule("at-six", Fraction(6))
    grouped = queue.pop_at(Fraction(4), Fraction(1), Fraction(6))
    assert (grouped.event_id, grouped.nominal_time, grouped.effective_time) == (
        "at-five", Fraction(5), Fraction(4),
    )
    assert queue.pop_at(Fraction(4), Fraction(1), Fraction(6)) is None
    assert queue.peek_next_time() == Fraction(6)
    assert queue.pop_at(Fraction(6), Fraction(0), Fraction(6)).event_id == "at-six"
    assert queue.pop_at(Fraction(7), Fraction(0), Fraction(6)) is None


def test_boundary_pop_preserves_stable_order():
    queue = PhysicalScheduler(max_events_per_time=4)
    queue.schedule("first", Fraction(4))
    queue.schedule("second", Fraction(4))
    assert [queue.pop_at(Fraction(4), Fraction(0), Fraction(4)).event_id for _ in range(2)] == ["first", "second"]
