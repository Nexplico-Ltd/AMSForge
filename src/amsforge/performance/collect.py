# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Bounded optional measurement with thread-local nesting and owner callbacks."""
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
from pathlib import Path
import threading
import time

NAMES = frozenset(('input', 'prepare', 'lower', 'compile', 'setup', 'execution', 'finalize', 'verify', 'publish',
    'des.dispatch', 'rust.advance', 'rust.replay', 'rust.batch', 'rust.transfer_bytes', 'sync.cycle', 'sync.a2d', 'sync.d2a', 'analog.advance', 'native.call',
    'trace.encode', 'trace.write', 'trace.finish', 'trace.fsync',
    'recording.append', 'recording.finish', 'recording.fsync',
    'callback.message', 'callback.status', 'callback.exit', 'callback.init_data', 'callback.data',
    'callback.thread_running', 'callback.vsrc', 'callback.isrc', 'callback.sync'))
_active = ContextVar('performance_collector', default=None)


class Collector:
    def __init__(self, clock_ns=time.perf_counter_ns):
        self.clock_ns = clock_ns
        self._local = threading.local()
        self._lock = threading.RLock()
        self._timers = {}
        self._counters = {}
        self.request = None
        self.directory: Path | None = None
        self.profiler = None

    @contextmanager
    def scope(self, name: str):
        if name not in NAMES:
            raise ValueError(f'unknown measurement name {name}')
        stack = getattr(self._local, 'stack', None)
        if stack is None:
            stack = self._local.stack = []
        frame = [self.clock_ns(), 0]
        stack.append(frame)
        try:
            yield
        finally:
            elapsed = self.clock_ns() - frame[0]
            stack.pop()
            if stack:
                stack[-1][1] += elapsed
            with self._lock:
                row = self._timers.setdefault(name, {'calls': 0, 'inclusive_ns': 0, 'exclusive_ns': 0})
                row['calls'] += 1
                row['inclusive_ns'] += elapsed
                row['exclusive_ns'] += elapsed-frame[1]

    def count(self, name: str, amount: int = 1):
        if name not in NAMES or type(amount) is not int or amount < 0:
            raise ValueError('invalid measurement counter')
        with self._lock:
            self._counters[name] = self._counters.get(name, 0)+amount

    def snapshot(self):
        with self._lock:
            return {'timers': {k: dict(v) for k, v in sorted(self._timers.items())},
                    'counters': dict(sorted(self._counters.items()))}


@contextmanager
def activate(request, collector):
    collector.request = request
    token = _active.set(collector)
    try:
        yield collector
    finally:
        _active.reset(token)


def current_collector():
    return _active.get()


def measured(name: str, *, owner=False):
    if name not in NAMES:
        raise ValueError(f'unknown measurement name {name}')
    def decorate(function):
        @wraps(function)
        def call(*args, **kwargs):
            collector = getattr(args[0], '_performance_collector', None) if owner else current_collector()
            if collector is None:
                return function(*args, **kwargs)
            collector.count(name)
            with collector.scope(name):
                return function(*args, **kwargs)
        return call
    return decorate
