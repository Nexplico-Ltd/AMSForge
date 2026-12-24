# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Lossless long-form scalar observations with explicit missing fields."""
import csv
import json
from amsforge.probes.selectors import render_selector, literal_path
from .model import RecordingError

HEADERS = ('sequence', 'signal_id', 'path', 'operation', 'acquisition', 'value_type', 'initialized', 'value',
           'tick', 'time_numerator', 'time_denominator', 'native_time_hex', 'requested_numerator',
           'requested_denominator', 'delta', 'phase', 'source_sequence', 'references')


def selected_signals(metadata, signal_ids=None):
    signals = {signal.signal_id: signal for signal in metadata.signals}
    if signal_ids is None:
        ids = tuple(sorted(signals))
    else:
        if type(signal_ids) is not tuple or not signal_ids or any(type(sid) is not str for sid in signal_ids):
            raise RecordingError('RECORDING_SELECTION', 'Export selection must contain signal IDs.')
        ids = tuple(sorted(set(signal_ids)))
    if not ids or any(sid not in signals for sid in ids):
        raise RecordingError('RECORDING_SELECTION', 'Export selection contains an unknown or unavailable signal.')
    return tuple(signals[sid] for sid in ids)


def write_csv(reader, stream, *, signal_ids=None):
    selected = {signal.signal_id: signal for signal in selected_signals(reader.metadata, signal_ids)}
    writer = csv.writer(stream, lineterminator='\n')
    writer.writerow(HEADERS)
    count = 0
    for row in reader.iter_observations():
        if row.signal_id not in selected:
            continue
        signal = selected[row.signal_id]
        time, requested = row.physical_time, row.requested_time
        writer.writerow((row.sequence, row.signal_id, render_selector(literal_path(signal.canonical_path)),
            row.operation, row.acquisition, row.value_type, 'true' if row.initialized else 'false',
            repr(row.value) if row.value is not None else '', row.tick,
            time.numerator if time is not None else '', time.denominator if time is not None else '',
            row.native_time_hex, requested.numerator if requested is not None else '',
            requested.denominator if requested is not None else '', row.delta, row.phase, row.source_sequence,
            json.dumps(dict(row.references), sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)))
        count += 1
    return count
