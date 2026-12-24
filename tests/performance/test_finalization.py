# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Finalization scopes expose actual durability calls without changing output."""
import gzip
import json
import os

import pytest

from amsforge.performance.collect import Collector, activate
from amsforge.performance.model import MeasurementRequest
from amsforge.probes.recording.model import Observation
from amsforge.probes.recording.sink import RecordingSink
from amsforge.runtime.trace_sink import TraceSink


def make_sink(kind, directory):
    if kind == 'trace':
        sink = TraceSink(directory)
        sink.append({'value': 7})
    else:
        sink = RecordingSink(directory)
        sink.append(Observation(0, 'sig_'+'a'*64, 'event_value', 'event_commit',
                                'integer', True, 7, tick=0))
    return sink


def check_flushed_bytes(kind, sink):
    raw = sink.path.read_bytes()
    if kind == 'trace':
        assert raw == b'{"value":7}\n'
    else:
        row = json.loads(gzip.decompress(raw))
        assert row['value'] == 7 and row['sequence'] == 0


@pytest.mark.parametrize('kind', ['trace', 'recording'])
def test_finalization_measures_one_actual_fsync_after_flush(tmp_path, monkeypatch, kind):
    sink = make_sink(kind, tmp_path)
    clock = [0]
    collector = Collector(lambda: clock[0])
    original = os.fsync

    def sync(descriptor):
        check_flushed_bytes(kind, sink)
        clock[0] += 7000
        original(descriptor)

    monkeypatch.setattr(os, 'fsync', sync)
    with activate(MeasurementRequest('instrumented', 'finish'), collector):
        path = sink.finish()
        assert sink.finish() == path
    data = collector.snapshot()
    assert data['timers'][kind+'.fsync'] == {'calls': 1, 'inclusive_ns': 7000, 'exclusive_ns': 7000}
    assert data['counters'][kind+'.fsync'] == 1
    assert data['timers'][kind+'.finish']['calls'] == 2
    assert data['timers'][kind+'.finish']['inclusive_ns'] == 7000
    assert data['timers'][kind+'.finish']['exclusive_ns'] == 0
    check_flushed_bytes(kind, sink)
    sink.abort()
    assert not path.exists()


@pytest.mark.parametrize('kind', ['trace', 'recording'])
def test_fsync_failure_is_measured_and_preserves_cleanup(tmp_path, monkeypatch, kind):
    sink = make_sink(kind, tmp_path)
    clock = [0]
    collector = Collector(lambda: clock[0])
    failure = OSError('injected sync failure')

    def fail(descriptor):
        check_flushed_bytes(kind, sink)
        clock[0] += 7000
        raise failure

    monkeypatch.setattr(os, 'fsync', fail)
    with activate(MeasurementRequest('instrumented', 'failed-finish'), collector):
        with pytest.raises(OSError) as caught:
            sink.finish()
    assert caught.value is failure
    data = collector.snapshot()
    assert data['timers'][kind+'.fsync']['inclusive_ns'] == 7000
    assert data['counters'][kind+'.fsync'] == 1
    assert data['timers'][kind+'.finish']['calls'] == 1
    sink.abort()
    assert not list(tmp_path.iterdir())
