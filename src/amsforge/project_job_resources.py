# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Parent resource sampling from input capture through publication decision."""

import os
import threading
import time

from amsforge.project_job_supervisor import _process_stats


class JobResources:
    def __init__(self, started_monotonic: float):
        self.started = started_monotonic
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = None
        row = _process_stats(os.getpid())
        if row is None:
            raise ValueError('mixed-project resource sampling requires Linux /proc')
        self._initial_cpu = row[4]
        self.parent_rss = row[3]
        self.parent_cpu = 0.0

    def sample(self):
        row = _process_stats(os.getpid())
        if row is not None:
            with self._lock:
                self.parent_rss = max(self.parent_rss, row[3])
                self.parent_cpu = max(self.parent_cpu, row[4] - self._initial_cpu)

    def _observe(self):
        while not self._stop.wait(.01):
            self.sample()

    def start(self):
        self._thread = threading.Thread(target=self._observe,
                                        name='amsforge-parent-resources', daemon=True)
        self._thread.start()
        return self

    def close(self):
        self.sample()
        self._stop.set()
        if self._thread is not None:
            self._thread.join()

    def evidence(self, outcome, *, budget, reserve):
        self.sample()
        with self._lock:
            parent_rss = max(self.parent_rss, outcome.parent_peak_rss_bytes)
            parent_cpu = self.parent_cpu
        return {
            'schema_version': '1.0', 'mode': 'process-group-worker',
            'deadline_seconds': budget, 'cleanup_reserve_seconds': reserve,
            'wall_seconds': time.monotonic() - self.started,
            'parent_peak_rss_bytes': parent_rss,
            'worker_peak_rss_bytes': outcome.worker_peak_rss_bytes,
            'descendants_peak_rss_bytes': outcome.descendants_peak_rss_bytes,
            'combined_peak_rss_bytes': max(parent_rss, outcome.combined_peak_rss_bytes),
            'parent_peak_cpu_seconds': parent_cpu,
            'worker_peak_cpu_seconds': outcome.worker_peak_cpu_seconds,
            'combined_peak_cpu_seconds': parent_cpu + outcome.worker_peak_cpu_seconds,
            'descendants_reaped': outcome.descendants_reaped,
        }
