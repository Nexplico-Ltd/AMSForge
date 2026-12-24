# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Concurrent durability barrier for staged sinks."""

import os
import threading

import pytest

from amsforge.runtime.durable_sync import fsync_concurrently
from amsforge.runtime.trace_sink import TraceSink
from amsforge.probes.recording.sink import RecordingSink


def test_fsync_concurrently_overlaps_calls(tmp_path, monkeypatch):
    barrier = threading.Barrier(3, timeout=5)
    seen = []
    def fsync(fd):
        seen.append(fd)
        barrier.wait()
    monkeypatch.setattr(os, 'fsync', fsync)
    files = [open(tmp_path / f'f{i}', 'wb') for i in range(3)]
    descriptors = [f.fileno() for f in files]
    try:
        fsync_concurrently(descriptors)
    finally:
        for f in files:f.close()
    assert sorted(seen) == sorted(descriptors)


def test_fsync_concurrently_waits_for_all_then_raises_first_error(tmp_path, monkeypatch):
    done = []
    def fsync(fd):
        if fd == bad:raise OSError(5, 'injected')
        done.append(fd)
    files = [open(tmp_path / f'f{i}', 'wb') for i in range(3)]
    bad = files[0].fileno()
    monkeypatch.setattr(os, 'fsync', fsync)
    try:
        with pytest.raises(OSError, match='injected'):
            fsync_concurrently([f.fileno() for f in files])
        assert sorted(done) == sorted(f.fileno() for f in files[1:])
    finally:
        for f in files:f.close()


def test_fsync_concurrently_accepts_no_descriptors():
    fsync_concurrently([])


def test_trace_sink_seal_defers_fsync_and_close(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(os, 'fsync', lambda fd:calls.append(fd))
    sink = TraceSink(tmp_path)
    sink.append({'a': 1})
    fd = sink.seal()
    assert calls == [] and sink.path.read_text() == '{"a":1}\n'
    assert sink.seal() == fd
    assert sink.close_sealed() == sink.path
    assert sink.finish() == sink.path and calls == []


def test_trace_sink_finish_still_syncs_once(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(os, 'fsync', lambda fd:calls.append(fd))
    sink = TraceSink(tmp_path)
    sink.append({'a': 1})
    sink.finish(); sink.finish()
    assert len(calls) == 1


def test_trace_sink_abort_after_seal_removes_file(tmp_path):
    sink = TraceSink(tmp_path)
    sink.append({'a': 1})
    sink.seal(); sink.abort()
    assert not sink.path.exists()


def _observations(count):
    from amsforge.probes.recording.model import Observation
    return [Observation(i, 'sig_'+'a'*64, 'event_value', 'event_commit', 'integer', True, i, tick=i) for i in range(count)]


def test_recording_sink_seal_matches_finish_bytes(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(os, 'fsync', lambda fd:calls.append(fd))
    outputs = []
    for mode in ('finish', 'seal'):
        directory = tmp_path / mode; directory.mkdir()
        sink = RecordingSink(directory, max_buffer_bytes=1024)
        for observation in _observations(200):sink.append(observation)
        calls.clear()
        if mode == 'seal':
            fd = sink.seal()
            assert calls == [] and sink.seal() == fd
            path = sink.close_sealed()
        else:path = sink.finish()
        outputs.append(path.read_bytes())
        assert sink.finish() == path and sink.total_count == 200
        assert len(calls) == (1 if mode == 'finish' else 0)
    assert outputs[0] == outputs[1]


def test_recording_sink_abort_after_seal_removes_file(tmp_path):
    sink = RecordingSink(tmp_path)
    for observation in _observations(3):sink.append(observation)
    sink.seal(); sink.abort()
    assert not sink.path.exists()


def test_concurrent_finish_keeps_per_stream_measurement_scopes(tmp_path):
    from amsforge.performance.collect import Collector, activate
    from amsforge.performance.model import MeasurementRequest
    from amsforge.project_commands import _finish_sinks
    collector = Collector()
    first, second = TraceSink(tmp_path), TraceSink(tmp_path)
    recording = RecordingSink(tmp_path)
    for observation in _observations(2):recording.append(observation)
    with activate(MeasurementRequest('instrumented', 'trial'), collector):
        _finish_sinks([first, second], recording)
    timers = collector.snapshot()['timers']
    assert timers['trace.fsync']['calls'] == 2 and timers['recording.fsync']['calls'] == 1
