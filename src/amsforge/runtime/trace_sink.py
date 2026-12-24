# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Ordered bounded buffering for privately staged NDJSON traces."""
from amsforge.performance.collect import measured
import json
import os
from pathlib import Path
import tempfile
import threading


class TraceSink:
    def __init__(self,directory: Path,*,mapper=None):
        descriptor,name=tempfile.mkstemp(prefix='.trace-',suffix='.ndjson',dir=directory)
        self.path=Path(name)
        self._stream=os.fdopen(descriptor,'w',encoding='utf-8',newline='\n')
        self._buffer=[]
        self._mapper=mapper or (lambda record:record)
        self._closed=False
        self._lock=threading.RLock()
        self._encoder=json.JSONEncoder(sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)

    @property
    def buffered_records(self):return len(self._buffer)

    def render(self,record: dict) -> str:
        """The exact line text (without the newline) that `append` writes for a record."""
        return self._encoder.encode(self._mapper(record))

    @measured('trace.write')
    def write_lines(self,blob,count: int) -> None:
        """Append pre-rendered newline-terminated lines; a single locked bulk write."""
        with self._lock:
            if self._closed:raise ValueError('trace sink is closed')
            self._flush(); self._stream.flush()
            self._stream.buffer.write(blob)

    @measured('trace.encode')
    def append(self,record: dict) -> None:
        with self._lock:
            if self._closed:raise ValueError('trace sink is closed')
            if not isinstance(record,dict):raise ValueError('trace record must be an object')
            line=self._encoder.encode(self._mapper(record))+'\n'
            self._buffer.append(line)
            if len(self._buffer)>=1024:self._flush()

    @measured('trace.write')
    def _flush(self):
        if self._buffer:
            self._stream.write(''.join(self._buffer))
        self._buffer.clear()

    def seal(self) -> int:
        """Flush buffered data and return the descriptor to synchronize; does not sync or close."""
        with self._lock:
            if self._closed:raise ValueError('trace sink is closed')
            self._flush(); self._stream.flush()
            return self._stream.fileno()

    def close_sealed(self) -> Path:
        with self._lock:
            if not self._closed:self._stream.close(); self._closed=True
            return self.path

    @measured('trace.fsync')
    def sync(self,descriptor: int) -> None:
        os.fsync(descriptor)

    @measured('trace.finish')
    def finish(self) -> Path:
        with self._lock:
            if not self._closed:
                self.sync(self.seal())
                self.close_sealed()
            return self.path

    def abort(self) -> None:
        with self._lock:
            if not self._closed:self._stream.close(); self._closed=True
            self._buffer.clear()
            self.path.unlink(missing_ok=True)
