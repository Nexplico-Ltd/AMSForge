# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Saved-only exact signal selection and timeline coordinates."""
from fractions import Fraction
from .model import Coordinate, ResolvedQuery, InspectionError


def fail(message):
    raise InspectionError('INSPECTION_QUERY', message)


def resolve_query(metadata, query):
    ticks = query.start_tick is not None or query.stop_tick is not None
    seconds = query.start_seconds is not None or query.stop_seconds is not None
    for value in (query.start_tick, query.stop_tick):
        if value is not None and (type(value) is not int or value < 0):
            fail('Tick bounds must be nonnegative integers.')
    for value in (query.start_seconds, query.stop_seconds, query.tick_period):
        if value is not None and (type(value) is not Fraction or value < 0):
            fail('Second bounds and periods must be exact nonnegative rationals.')
    if query.tick_period == 0:
        fail('Tick period must be positive.')
    if query.limit is not None and (type(query.limit) is not int or query.limit <= 0):
        fail('Display limit must be positive.')
    if ticks and seconds:
        fail('Tick and second bounds cannot be combined.')
    mixed = metadata.tick_period is not None
    if mixed and (ticks or query.tick_period is not None):
        fail('Mixed recordings use saved physical time and reject tick bounds/overrides.')
    period = metadata.tick_period if mixed else query.tick_period
    if seconds and period is None:
        fail('Event-only second bounds require an explicit tick period.')
    start = query.start_seconds if seconds else query.start_tick
    stop = query.stop_seconds if seconds else query.stop_tick
    if ticks and period is not None:
        start = start * period if start is not None else None
        stop = stop * period if stop is not None else None
    if start is not None and stop is not None and start > stop:
        fail('Range start exceeds its stop.')
    selected = set()
    for selector in query.signal_selectors:
        matches = [s for s in metadata.signals if s.signal_id == selector]
        if not matches:
            matches = [s for s in metadata.signals if selector in {'.'.join(p) for p in (s.canonical_path, *s.aliases)}]
            # A dotted spelling can hide distinct segmented paths even within one signal.
            paths = {p for s in matches for p in (s.canonical_path, *s.aliases) if '.'.join(p) == selector}
            if len(paths) > 1:
                fail('Ambiguous dotted path; select the recorded signal ID.')
        if len(matches) != 1:
            fail(f'Unknown or ambiguous recorded signal: {selector!r}')
        selected.add(matches[0].signal_id)
    signals = tuple(s for s in metadata.signals if not query.signal_selectors or s.signal_id in selected)
    return ResolvedQuery(signals, Fraction(start) if start is not None else None,
                         Fraction(stop) if stop is not None else None,
                         'seconds' if period is not None else 'ticks', period, query.limit)


def coordinate(row, query):
    if row.tick is not None:
        return Coordinate(Fraction(row.tick) * (query.tick_period or 1),
                          'event_seconds' if query.tick_period is not None else 'event_tick')
    if row.physical_time is not None:
        return Coordinate(row.physical_time, 'physical_time')
    if row.requested_time is not None:
        return Coordinate(row.requested_time, 'requested_time')
    return Coordinate(Fraction.from_float(float.fromhex(row.native_time_hex)), 'native_time')


def in_range(value, query):
    return (query.start is None or value >= query.start) and (query.stop is None or value <= query.stop)
