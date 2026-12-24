# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
from fractions import Fraction
import json
import pytest
from amsforge.ir.partition import partition_mixed_ir
from amsforge.runtime.event_session import EventSession
from amsforge.runtime.physical_time import CosimConfig
from amsforge.runtime.event_values import EventExecutionError
from tests.ir.test_cross_ir import cross_ir


def test_cross_body_waits_until_explicit_activation_and_records_same_value_writes():
    m=partition_mixed_ir(cross_ir()).event
    s=EventSession.for_cosimulation(m,CosimConfig(Fraction(1),Fraction(3)),())
    assert s.state['count']==0 and s.next_time() is None
    for i in (1,2,3):
        s.activate_cross('pc',time=Fraction(i),monitor_id='c0',observation_id=i)
        s.drain_at(Fraction(i))
    assert s.state['count']==1
    _,raw=s.physical_trace_bytes()
    records=[json.loads(line) for line in raw.splitlines()]
    assert [r['value'] for r in records]==[1,1,1]
    assert [r['statement_id'] for r in records]==['s0','s0','s0']


def test_direct_cross_activation_cannot_fire_at_zero_or_wrong_body():
    s=EventSession.for_cosimulation(partition_mixed_ir(cross_ir()).event,CosimConfig(Fraction(1),Fraction(3)),())
    with pytest.raises(EventExecutionError):s.activate_cross('pc',time=Fraction(0),monitor_id='c0',observation_id=1)
    with pytest.raises(EventExecutionError):s.activate_cross('missing',time=Fraction(1),monitor_id='c0',observation_id=1)


def test_source_cross_cannot_execute_without_an_analog_session():
    from amsforge.ir import IRValidationError
    with pytest.raises((EventExecutionError,IRValidationError)):
        EventSession(partition_mixed_ir(cross_ir()).event)
