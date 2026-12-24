# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Drain diagnostic output while limiting its disk footprint independently of traces."""
import threading

LIMIT_BYTES = 1024*1024
MARKER = b'\n[diagnostic output truncated; discarded byte count is in trial.json]\n'


class BoundedLog:
    def __init__(self, path, stream):
        self.path, self.stream = path, stream
        self.discarded_bytes = 0
        self.error = None
        self._thread = threading.Thread(target=self._copy, name='benchmark-log', daemon=True)
        self._thread.start()

    def _copy(self):
        remaining = LIMIT_BYTES-len(MARKER)
        try:
            with self.path.open('wb') as output:
                while block := self.stream.read1(65536):
                    accepted = min(len(block), remaining)
                    output.write(block[:accepted]); output.flush()
                    remaining -= accepted
                    self.discarded_bytes += len(block)-accepted
                if self.discarded_bytes:
                    output.write(MARKER)
        except Exception as exc:
            self.error = exc
        finally:
            self.stream.close()

    def finish(self):
        self._thread.join(timeout=2)
        if self._thread.is_alive():
            raise RuntimeError('diagnostic pipe still has an owner after process cleanup')
        if self.error is not None:
            raise OSError(f'diagnostic capture failed: {self.error}')
