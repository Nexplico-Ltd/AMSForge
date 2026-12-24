# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Strict accepted sign transitions independent of ngspice or binary A2D."""
from fractions import Fraction
import pytest
from amsforge.runtime.cosim_contracts import AnalogArrival, CosimError


def test_cross_sign_history_survives_exact_zero_plateau():
    from amsforge.runtime.cross_events import CrossSignState
    state=CrossSignState(0);state.initialize(-1.)
    assert [state.accept(v) for v in (0.,0.,1.,0.,-1.)]==[None,None,1,None,-1]


@pytest.mark.parametrize('initial,values,expected',[
 (0.,[0.,1.,0.,1.],[None,None,None,None]),
 (0.,[-1.,0.,-1.],[None,None,None]),
 (-1.,[0.,-1.,0.,1.],[None,None,None,1]),
 (1.,[0.,1.,0.,-1.],[None,None,None,-1]),
])
def test_touch_and_initial_zero_do_not_invent_crossings(initial,values,expected):
    from amsforge.runtime.cross_events import CrossSignState
    s=CrossSignState(0);s.initialize(initial)
    assert [s.accept(v) for v in values]==expected


def test_direction_filter_updates_private_history():
    from amsforge.runtime.cross_events import CrossSignState
    s=CrossSignState(1);s.initialize(1.)
    assert [s.accept(v) for v in (-1.,1.,-1.,1.)]==[None,1,None,1]


@pytest.mark.parametrize('value',[float('nan'),float('inf'),True,'1'])
def test_cross_monitor_rejects_nonfinite_or_non_numeric_values(value):
    from amsforge.runtime.cross_events import CrossSignState
    with pytest.raises(CosimError):CrossSignState(0).initialize(value)


def test_cross_batch_validates_before_ordering():
    from amsforge.runtime.cross_events import CrossBinding,CrossNotification,validate_cross_batch
    from tests.ir.test_cross_ir import cross_ir
    span=cross_ir().span
    bindings=(CrossBinding('a','pa',0,span),CrossBinding('b','pb',1,span))
    arrival=AnalogArrival(Fraction(1),(),(CrossNotification('b',1,1),CrossNotification('a',-1,1)))
    assert [n.monitor_id for n in validate_cross_batch(arrival,bindings)]==['a','b']
    for batch in [(CrossNotification('x',1,1),),(CrossNotification('b',-1,1),),
                  (CrossNotification('a',1,True),),(CrossNotification('a',1,1),)*2]:
        with pytest.raises(CosimError):validate_cross_batch(AnalogArrival(Fraction(1),(),batch),bindings)


def test_legacy_analog_arrival_has_no_source_cross_events():
    assert AnalogArrival(Fraction(0),()).cross_notifications==()
