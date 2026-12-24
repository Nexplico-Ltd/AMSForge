# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import gzip
import pytest


def test_gzip_is_reproducible_and_byte_bounded(tmp_path):
    from amsforge.probes.recording.model import Observation
    from amsforge.probes.recording.sink import RecordingSink
    outputs = []
    for _ in range(2):
        sink = RecordingSink(tmp_path, max_buffer_bytes=1024)
        for index in range(1000):
            sink.append(Observation(index, 'sig_'+'a'*64, 'event_value', 'event_commit', 'integer', True, index, tick=index))
            assert sink.buffered_bytes <= 1024
        path = sink.finish()
        outputs.append(path.read_bytes())
        assert len(gzip.decompress(outputs[-1]).splitlines()) == 1000
        assert sink.total_count == 1000
        assert sink.finish() == path
        with pytest.raises(ValueError):
            sink.append(Observation(1000, 'sig_'+'a'*64, 'event_value', 'event_commit', 'integer', True, 0, tick=1000))
        sink.abort()
        assert not path.exists()
    assert outputs[0] == outputs[1]
    assert outputs[0][4:8] == b'\0\0\0\0'
    assert not outputs[0][3] & 8


def test_sink_failure_cleanup_and_record_size_limit(tmp_path):
    from amsforge.probes.recording.model import Observation, RecordingError
    from amsforge.probes.recording.sink import RecordingSink
    sink = RecordingSink(tmp_path)
    with pytest.raises(RecordingError):
        sink.append(Observation(0, 'sig_'+'a'*64, 'event_value', 'event_commit', 'real', True, float('nan'), tick=0))
    with pytest.raises(RecordingError):
        sink.append(Observation(0, 'sig_'+'a'*64, 'event_value', 'event_commit', 'real', True, 1.0, tick=0,
                                references=(('statement_id', 'x'*(1024*1024)),)))
    sink.abort()
    assert list(tmp_path.iterdir()) == []
