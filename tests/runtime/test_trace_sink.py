# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import json
import pytest
from amsforge.runtime.trace_sink import TraceSink


def test_trace_sink_order_cleanup_and_bounded_buffer(tmp_path):
    sink=TraceSink(tmp_path)
    for i in range(100000):
        sink.append({'sequence':i})
        assert sink.buffered_records<=1024
    path=sink.finish()
    assert [json.loads(line)['sequence'] for line in path.read_text().splitlines()]==list(range(100000))
    with pytest.raises(ValueError):sink.append({'late':1})
    sink.abort()
    assert not path.exists()


def test_sink_failure_removes_staged_file(tmp_path):
    sink=TraceSink(tmp_path)
    sink.append({'valid':1})
    with pytest.raises(ValueError):sink.append({'invalid':float('nan')})
    sink.abort()
    assert not list(tmp_path.iterdir())


def test_streamed_physical_traces_match_in_memory(tmp_path):
    from fractions import Fraction
    from amsforge.runtime.event_session import EventSession
    from amsforge.runtime.physical_time import CosimConfig
    from amsforge.project_commands import _physical_assignment
    from tests.ir.test_project_ir import build
    ir=build(tmp_path,'module top; integer x=0; initial begin x <= #(1) 1; #2 x=0; end endmodule')
    config=CosimConfig(Fraction(1),Fraction(3))
    expected=EventSession.for_cosimulation(ir,config,())
    event_sink=TraceSink(tmp_path);assignment_sink=TraceSink(tmp_path,mapper=_physical_assignment)
    streamed=EventSession.for_cosimulation(ir,config,(),event_sink=event_sink,assignment_sink=assignment_sink)
    for time in (Fraction(0),Fraction(1),Fraction(2)):
        expected.drain_at(time);streamed.drain_at(time)
    events,assignments=expected.physical_trace_bytes()
    assert event_sink.finish().read_bytes()==events
    assert assignment_sink.finish().read_bytes()==assignments
    assert streamed.scheduler.trace()==()
    assert streamed.state==expected.state


def test_trace_encoding_reuses_setup_and_preserves_canonical_bytes(tmp_path, monkeypatch):
    records = [{'value': index, 'text': 'caf\u00e9', 'nested': {'z': 1, 'a': 2}} for index in range(10)]
    expected = ''.join(json.dumps(record, sort_keys=True, separators=(',', ':'),
                                 ensure_ascii=False, allow_nan=False) + '\n' for record in records)
    constructors = []
    original = json.JSONEncoder
    def encoder(*args, **kwargs):
        constructors.append(1)
        return original(*args, **kwargs)
    monkeypatch.setattr(json, 'JSONEncoder', encoder)
    sink = TraceSink(tmp_path)
    for record in records:
        sink.append(record)
    assert sink.finish().read_text() == expected
    assert len(constructors) <= 1
