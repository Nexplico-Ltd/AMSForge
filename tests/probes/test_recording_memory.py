# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from fractions import Fraction
import tracemalloc
import pytest


@pytest.mark.parametrize('count',(100000,1000000))
def test_recording_buffer_is_independent_of_run_length(tmp_path,count):
    from amsforge.probes.recording.model import Observation
    from amsforge.probes.recording.sink import RecordingSink
    sink=RecordingSink(tmp_path,max_buffer_bytes=65536)
    tracemalloc.start()
    try:
        for sequence in range(count):
            sink.append(Observation(sequence,'sig_'+'a'*64,'event_value','event_commit','integer',True,
                                    sequence%2,tick=sequence))
            assert sink.buffered_bytes<=65536
        _,peak=tracemalloc.get_traced_memory()
    finally:tracemalloc.stop()
    sink.finish()
    assert sink.total_count==count
    assert peak<4*1024*1024
    sink.abort()


def test_requested_grid_is_lazy_for_a_trillion_points():
    from amsforge.probes.recording.model import RecordingPolicy,RequestedGrid
    from amsforge.probes.recording.policy import iter_requested_times
    policy=RecordingPolicy(False,requested_grid=RequestedGrid(Fraction(0),Fraction(1,10**12),Fraction(1)))
    tracemalloc.start()
    try:
        times=iter_requested_times(policy,horizon=Fraction(1))
        assert [next(times) for _ in range(3)]==[Fraction(0),Fraction(1,10**12),Fraction(2,10**12)]
        _,peak=tracemalloc.get_traced_memory()
    finally:tracemalloc.stop()
    assert peak<65536
