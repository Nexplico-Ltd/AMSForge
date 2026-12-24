# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import threading

import pytest


def test_nested_inclusive_exclusive():
    from amsforge.performance.collect import Collector
    ticks = iter((0, 10, 40, 100))
    c = Collector(lambda: next(ticks))
    with c.scope('execution'):
        with c.scope('des.dispatch'):
            pass
    data = c.snapshot()['timers']
    assert data['execution'] == {'calls': 1, 'inclusive_ns': 100, 'exclusive_ns': 70}
    assert data['des.dispatch']['inclusive_ns'] == 30


def test_exception_closes_scope():
    from amsforge.performance.collect import Collector
    c = Collector()
    with pytest.raises(RuntimeError):
        with c.scope('execution'):
            raise RuntimeError('failure')
    assert c.snapshot()['timers']['execution']['calls'] == 1


def test_disabled_does_not_read_clock():
    from amsforge.performance.collect import measured
    @measured('execution')
    def body(value):
        return value+1
    assert body(2) == 3


def test_callback_thread_uses_owner():
    from amsforge.performance.collect import Collector, measured
    c = Collector()
    class Owner:
        _performance_collector = c
        @measured('callback.data', owner=True)
        def call(self):
            return 7
    thread = threading.Thread(target=Owner().call)
    thread.start(); thread.join()
    assert c.snapshot()['timers']['callback.data']['calls'] == 1


def test_counter_definitions():
    from amsforge.performance.collect import Collector, activate, measured
    from amsforge.performance.model import MeasurementRequest
    c = Collector()
    @measured('des.dispatch')
    def dispatch():
        pass
    with activate(MeasurementRequest('instrumented', 'test'), c):
        dispatch(); dispatch()
    assert c.snapshot()['counters']['des.dispatch'] == 2
    with pytest.raises(ValueError):
        c.count('arbitrary-event-id')


def test_aggregate_storage_is_bounded():
    from amsforge.performance.collect import Collector
    c = Collector()
    for _ in range(100000):
        with c.scope('des.dispatch'):
            pass
    assert len(c.snapshot()['timers']) == 1
    assert c.snapshot()['timers']['des.dispatch']['calls'] == 100000


def test_adapter_initialization_is_measured_separately(tmp_path):
    from fractions import Fraction
    from amsforge.backends.ngspice.cosim_config import NgspiceCosimConfig
    from amsforge.performance.collect import Collector, activate
    from amsforge.performance.model import MeasurementRequest
    from tests.backend.test_ngspice_cosim_adapter import setup
    adapter, _, _, _ = setup(tmp_path, config=NgspiceCosimConfig((), (), Fraction(1,100), 1.))
    c = Collector()
    try:
        with activate(MeasurementRequest('instrumented', 'setup'), c):
            assert adapter.initialize((), ()).time == 0
        assert c.snapshot()['timers']['setup']['calls'] == 1
    finally:
        adapter.close()
