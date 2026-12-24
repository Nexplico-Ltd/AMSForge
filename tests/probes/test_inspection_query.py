# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
from dataclasses import replace
from fractions import Fraction as F
import pytest
from tests.probes.test_recording_reader import make_recording
from amsforge.probes.recording.model import Observation


def api():
    from amsforge.probes.inspection.model import InspectionQuery, InspectionError, ResolvedQuery
    from amsforge.probes.inspection.query import coordinate, resolve_query, in_range
    return InspectionQuery, InspectionError, ResolvedQuery, coordinate, resolve_query, in_range


def test_native_and_requested_coordinates_are_distinct():
    Q,E,R,coordinate,resolve,inside=api()
    q=R((),None,None,'seconds',F(1,10),200)
    row=Observation(0,'sig_'+'a'*64,'voltage','accepted_analog','real',True,1.,native_time_hex=(.1).hex())
    assert coordinate(row,q).value==F.from_float(.1)!=F(1,10)
    requested=replace(row,acquisition='requested_analog',requested_time=F(1,10))
    assert coordinate(requested,q).value==F(1,10)
    assert requested.native_time_hex==row.native_time_hex


def test_selection_aliases_limits_and_inclusive_ticks(tmp_path,make_context):
    Q,E,R,coordinate,resolve,inside=api()
    _,meta=make_recording(tmp_path,make_context)
    sid=meta.signals[0].signal_id
    q=resolve(meta,Q((sid,'top.x',sid),start_tick=10,stop_tick=20))
    assert len(q.signals)==1 and q.limit==200
    assert [inside(F(t),q) for t in (9,10,20,21)]==[False,True,True,False]
    assert coordinate(Observation(0,sid,'event_value','initial','integer',False,None,tick=2**80+1),q).value==2**80+1
    converted=resolve(meta,Q(tick_period=F(1,10),start_tick=10))
    assert converted.start==1 and converted.time_unit=='seconds'
    assert coordinate(Observation(0,sid,'event_value','initial','integer',False,None,tick=3),converted).value==F(3,10)


@pytest.mark.parametrize('kwargs',[
    {'signal_selectors':('missing',)}, {'limit':0}, {'limit':True},
    {'start_tick':True}, {'start_tick':-1}, {'start_tick':2,'stop_tick':1},
    {'start_seconds':F(0)}, {'start_seconds':F(0),'start_tick':0},
    {'tick_period':F(0)}, {'start_seconds':F(2),'stop_seconds':F(1),'tick_period':F(1)},
])
def test_invalid_queries_fail(tmp_path,make_context,kwargs):
    Q,E,R,coordinate,resolve,inside=api()
    _,meta=make_recording(tmp_path,make_context)
    with pytest.raises(E):resolve(meta,Q(**kwargs))


def test_mixed_bounds_override_and_dotted_ambiguity(tmp_path,make_context):
    Q,E,R,coordinate,resolve,inside=api()
    _,meta=make_recording(tmp_path,make_context)
    mixed=replace(meta,tick_period=F(1,10))
    for query in (Q(start_tick=0),Q(tick_period=F(1,10))):
        with pytest.raises(E):resolve(mixed,query)
    signal=meta.signals[0]
    a=replace(signal,canonical_path=('top','a.b'),aliases=())
    b=replace(signal,signal_id='sig_'+'b'*64,canonical_path=('top','a','b'),aliases=())
    ambiguous=replace(meta,signals=(a,b))
    with pytest.raises(E):resolve(ambiguous,Q(('top.a.b',)))
    assert resolve(ambiguous,Q((a.signal_id,))).signals==(a,)
    control=replace(signal,canonical_path=('top','x\x1b[2J'),aliases=())
    assert resolve(replace(meta,signals=(control,)),Q(('top.x\x1b[2J',))).signals==(control,)
