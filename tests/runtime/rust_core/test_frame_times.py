# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Frame-local time reuse retains strict transport validation."""
from fractions import Fraction
import pytest
from amsforge.runtime.rust_core.loader import RustEngineError


def decoder():
    from amsforge.runtime.rust_core.physical_adapter import _FrameTimes
    return _FrameTimes()


def test_repeated_valid_times_reuse_exact_immutable_values():
    times=decoder()
    wire=times.wire(['1','3'])
    record=times.record({'numerator':1,'denominator':3})
    assert wire==record==Fraction(1,3)
    assert times.wire(['1','3']) is wire
    assert times.record({'numerator':1,'denominator':3}) is record
    assert times.wire(['2','3'])==Fraction(2,3)
    assert times.record({'numerator':2,'denominator':3})==Fraction(2,3)


@pytest.mark.parametrize('raw',[
    {'numerator':False,'denominator':1},
    {'numerator':0,'denominator':True},
    {'numerator':0.0,'denominator':1},
    {'numerator':0,'denominator':1.0},
    {'numerator':0,'denominator':1,'extra':0},
    {'numerator':0,'denominator':2},
    {'numerator':2,'denominator':6},
    {'numerator':-1,'denominator':3},
    {'numerator':0,'denominator':0},
    None,[],{'numerator':0},
])
def test_warm_record_cache_rejects_invalid_or_noncanonical_times(raw):
    times=decoder()
    times.record({'numerator':0,'denominator':1})
    times.record({'numerator':1,'denominator':3})
    with pytest.raises(RustEngineError):
        times.record(raw)


@pytest.mark.parametrize('raw',[
    ('0','1'),[False,'1'],['0',True],['00','1'],['0','01'],
    ['0','2'],['2','6'],['1','0'],['-1','3'],['A','3'],None,{},['1'],
])
def test_warm_wire_cache_rejects_invalid_or_noncanonical_times(raw):
    times=decoder()
    times.wire(['0','1'])
    times.wire(['1','3'])
    with pytest.raises(ValueError):
        times.wire(raw)


def test_mutating_transport_containers_does_not_reuse_a_stale_value():
    times=decoder()
    wire=['1','3'];record={'numerator':1,'denominator':3}
    assert times.wire(wire)==times.record(record)==Fraction(1,3)
    wire[0]='2';record['numerator']=2
    assert times.wire(wire)==times.record(record)==Fraction(2,3)
    wire[1]='6';record['denominator']=6
    with pytest.raises(ValueError):times.wire(wire)
    with pytest.raises(RustEngineError):times.record(record)


def test_time_reuse_preserves_huge_rational_coordinates():
    times=decoder()
    expected=Fraction(2**4096+1,2**4096)
    wire=[format(expected.numerator,'x'),format(expected.denominator,'x')]
    record={'numerator':expected.numerator,'denominator':expected.denominator}
    assert times.wire(wire)==times.record(record)==expected


@pytest.mark.rust_native
@pytest.mark.parametrize('damage',['record_bool','record_float','record_extra','record_noncanonical',
                                   'wire_noncanonical','wire_type','duplicate_record_key'])
def test_corrupt_later_time_in_real_frame_closes_before_output(damage):
    import json
    from types import SimpleNamespace
    from tests.runtime.rust_core.test_lower import build
    from amsforge.runtime.physical_session import create_physical_session
    from amsforge.runtime.physical_time import CosimConfig
    module=build('module m; integer clk,x,y,unused; initial begin x=1; y=2; end always @(posedge clk) unused=1; endmodule')
    events,assignments,commits=[],[],[]
    session=create_physical_session(module,CosimConfig(Fraction(1),Fraction(2)),(),
        event_engine='rust',event_sink=events,assignment_sink=assignments,on_commit=commits.append)
    core=session._core
    class Corrupt:
        def __getattr__(self,name):return getattr(core,name)
        def drain_at(self,*args,**kwargs):
            batch=core.drain_at(*args,**kwargs);raw=bytes(batch.payload)
            n=int.from_bytes(raw[:4],'little');header=json.loads(raw[4:4+n])
            event_bytes=raw[4+n:4+n+header['event_bytes']]
            rows=[json.loads(line) for line in raw[4+n+header['event_bytes']:].splitlines()]
            assert len(rows)==len(header['commits'])==2
            if damage=='record_bool':rows[1]['time']['numerator']=False
            elif damage=='record_float':rows[1]['time']['numerator']=0.0
            elif damage=='record_extra':rows[1]['time']['extra']=0
            elif damage=='record_noncanonical':rows[1]['time']['denominator']=2
            elif damage=='wire_noncanonical':header['commits'][1]['time']=['00','1']
            elif damage=='wire_type':header['commits'][1]['time']=[False,'1']
            encoded=[json.dumps(row).encode() for row in rows]
            if damage=='duplicate_record_key':
                original=json.dumps(rows[1]['time']).encode()
                encoded[1]=encoded[1].replace(original,b'{"denominator":1,"denominator":1,"numerator":0}')
            assignment_bytes=b'\n'.join(encoded)+b'\n'
            header['assignment_bytes']=len(assignment_bytes)
            h=json.dumps(header).encode()
            return SimpleNamespace(payload=len(h).to_bytes(4,'little')+h+event_bytes+assignment_bytes,
                status=batch.status,completed_dispatches=batch.completed_dispatches)
    session._core=Corrupt()
    with pytest.raises(RustEngineError):session.drain_at(Fraction(0))
    assert session.terminal
    assert events==assignments==commits==[]


@pytest.mark.rust_native
def test_split_frames_revalidate_times_once_in_each_frame(monkeypatch):
    from collections import Counter
    import json
    from tests.runtime.rust_core.test_lower import build
    import amsforge.runtime.rust_core.physical_adapter as adapter
    from amsforge.runtime.physical_time import CosimConfig
    module=build('module m; integer clk,x,y,z,unused; initial begin x=1; y=2; z=3; end always @(posedge clk) unused=1; endmodule')
    session=adapter.RustPhysicalSession(module,CosimConfig(Fraction(1),Fraction(2)),())
    monkeypatch.setattr(adapter,'_MAX_RECORDS',2)
    monkeypatch.setattr(adapter,'_MAX_DISPATCHES',1)
    original_parse=session._parse
    original_decode=adapter.decode_time
    original_record=adapter._time_record
    frames=[]
    def parse(batch):
        raw=bytes(batch.payload);n=int.from_bytes(raw[:4],'little');h=json.loads(raw[4:4+n])
        frames.append((bool(h['commits'] or h['first_event']),Counter(),Counter()))
        return original_parse(batch)
    def decode(raw):
        frames[-1][1][tuple(raw)]+=1
        return original_decode(raw)
    def record(raw):
        frames[-1][2][(raw['numerator'],raw['denominator'])]+=1
        return original_record(raw)
    monkeypatch.setattr(session,'_parse',parse)
    monkeypatch.setattr(adapter,'decode_time',decode)
    monkeypatch.setattr(adapter,'_time_record',record)
    try:
        session.drain_at(Fraction(0))
        assert {name:session.state[name] for name in ('x','y','z')}=={'x':1,'y':2,'z':3}
        nonempty=[(wire,record) for has_times,wire,record in frames if has_times]
        assert len(nonempty)>=2
        assert all(wire==Counter({('0','1'):1}) and record==Counter({(0,1):1})
                   for wire,record in nonempty)
    finally:
        session.close()
