# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Privately staged deterministic gzip with bounded byte buffering."""
from amsforge.performance.collect import measured
from collections import Counter
import gzip
import json
import os
from pathlib import Path
import tempfile
import threading
from .codec import _encode_observation
from .model import RecordingError


class RecordingSink:
    def __init__(self, directory: Path, *, max_buffer_bytes: int = 1048576):
        if type(max_buffer_bytes) is not int or max_buffer_bytes <= 0:
            raise ValueError('Buffer limit must be positive.')
        descriptor, name = tempfile.mkstemp(prefix='.probe-recording-', suffix='.gz', dir=directory)
        self.path = Path(name)
        self._raw = os.fdopen(descriptor, 'wb')
        self._stream = gzip.GzipFile(filename='', fileobj=self._raw, mode='wb', mtime=0, compresslevel=6)
        self._buffer = bytearray()
        self._limit = max_buffer_bytes
        self._closed = False
        self._sealed = False
        self._counts = Counter()
        self.total_count = 0
        self._lock = threading.RLock()
        self._encoder = json.JSONEncoder(sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)

    @property
    def buffered_bytes(self):
        return len(self._buffer)

    @property
    def counts(self):
        return tuple((sid, acquisition, count) for (sid, acquisition), count in sorted(self._counts.items()))

    @measured('recording.append')
    def append(self, observation):
        with self._lock:
            if self._closed:
                raise ValueError('Recording sink is closed.')
            line = _encode_observation(observation, self._encoder)
            if observation.sequence != self.total_count:
                raise RecordingError('RECORDING_ORDER', 'Recording sequence is not contiguous.')
            if len(self._buffer) + len(line) > self._limit:
                self._stream.write(self._buffer)
                self._buffer.clear()
            if len(line) > self._limit:
                self._stream.write(line)
            else:
                self._buffer.extend(line)
            self.total_count += 1
            self._counts[observation.signal_id, observation.acquisition] += 1

    def seal(self):
        """Complete the gzip stream and return the descriptor to synchronize; does not sync or close."""
        with self._lock:
            if self._closed:
                raise ValueError('Recording sink is closed.')
            if not self._sealed:
                self._stream.write(self._buffer)
                self._buffer.clear()
                self._stream.close()
                self._raw.flush()
                self._sealed = True
            return self._raw.fileno()

    def close_sealed(self):
        with self._lock:
            if not self._closed:
                self._raw.close()
                self._closed = True
            return self.path

    @measured('recording.fsync')
    def sync(self, descriptor):
        os.fsync(descriptor)

    @measured('recording.finish')
    def finish(self):
        with self._lock:
            if not self._closed:
                self.sync(self.seal())
                self.close_sealed()
            return self.path

    def abort(self):
        with self._lock:
            try:
                if not self._closed:
                    try:
                        self._stream.close()
                    finally:
                        self._raw.close()
            finally:
                self._closed = True
                self._buffer.clear()
                self.path.unlink(missing_ok=True)
