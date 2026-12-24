# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Recording byte compatibility, setup reuse, bounded writes and failure cleanup."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from fractions import Fraction
import gzip
import json

import pytest
from amsforge.probes.recording.codec import encode_observation, decode_observation, MAX_RECORD_BYTES
from amsforge.probes.recording.model import Observation, RecordingError
from amsforge.probes.recording.sink import RecordingSink
from tests.probes.recording_reference import reference_encode, reference_gzip

BASE=Observation(0,'sig_'+'a'*64,'event_value','event_commit','integer',True,0,tick=0)


def observations():
    return [BASE, replace(BASE,acquisition='initial',initialized=False,value=None),
        replace(BASE,acquisition='initial',value=2**100),
        replace(BASE,value_type='real',value=-0.0,delta=2,phase='nonblocking-update',source_sequence=5),
        replace(BASE,operation='bridge_value',acquisition='bridge_transfer',tick=None,physical_time=Fraction(1,3)),
        Observation(4,BASE.signal_id,'voltage','accepted_analog','real',True,1.25,
                    physical_time=Fraction(1,8),native_time_hex=(.125).hex()),
        Observation(5,BASE.signal_id,'voltage','requested_analog','real',True,1.25,
                    physical_time=Fraction(1,8),requested_time=Fraction(1,9),native_time_hex=(.125).hex()),
        replace(BASE,references=(('statement_id','caf\u00e9\n"\\'),('source',4)))]


@pytest.mark.parametrize('row',observations())
def test_recording_encoder_matches_control(row):
    assert encode_observation(row)==reference_encode(row)
    decoded=decode_observation(encode_observation(row))
    assert decoded==row
    if row.value_type=='real':assert decoded.value.hex()==row.value.hex()


def test_subclass_fields_are_not_dropped():
    @dataclass(frozen=True,slots=True)
    class Extended(Observation):
        note:str='caf\u00e9'
    row=Extended(**{name:getattr(BASE,name) for name in BASE.__dataclass_fields__})
    assert encode_observation(row)==reference_encode(row)
    assert json.loads(encode_observation(row))['note']=='caf\u00e9'
    with pytest.raises(RecordingError):decode_observation(encode_observation(row))


def test_recording_sink_reuses_encoder_and_exact_type_fields(tmp_path,monkeypatch):
    from amsforge.probes.recording import codec
    rows=[replace(BASE,sequence=i,tick=i) for i in range(20)]
    expected=reference_gzip(rows,1024)
    sink=RecordingSink(tmp_path,max_buffer_bytes=1024)
    calls=[];encoder=json.JSONEncoder;fields=codec.fields
    def make_encoder(*args,**kwargs):calls.append('encoder');return encoder(*args,**kwargs)
    def discover(*args,**kwargs):calls.append('fields');return fields(*args,**kwargs)
    monkeypatch.setattr(json,'JSONEncoder',make_encoder);monkeypatch.setattr(codec,'fields',discover)
    for row in rows:sink.append(row)
    assert sink.finish().read_bytes()==expected
    assert calls==[]
    sink.abort()


@pytest.mark.parametrize('limit',[64,512,1024])
def test_recording_reference_bytes_across_boundaries(tmp_path,limit):
    rows=[replace(BASE,sequence=i,tick=i,references=(('statement_id','x'*(2000 if i==7 else 1)),)) for i in range(30)]
    sink=RecordingSink(tmp_path,max_buffer_bytes=limit)
    for row in rows:
        sink.append(row);assert sink.buffered_bytes<=limit
    expected=reference_gzip(rows,limit)
    assert sink.finish().read_bytes()==expected
    assert gzip.decompress(expected)==b''.join(reference_encode(r) for r in rows)
    assert sink.total_count==30 and sink.counts==((BASE.signal_id,'event_commit',30),)
    sink.abort()


def test_exact_record_and_buffer_size_boundary(tmp_path):
    base=replace(BASE,references=(('statement_id',''),))
    padding=MAX_RECORD_BYTES-len(reference_encode(base))
    row=replace(base,references=(('statement_id','x'*padding),))
    assert len(encode_observation(row))==MAX_RECORD_BYTES
    sink=RecordingSink(tmp_path,max_buffer_bytes=MAX_RECORD_BYTES)
    sink.append(row);assert sink.buffered_bytes==MAX_RECORD_BYTES
    assert sink.finish().read_bytes()==reference_gzip([row],MAX_RECORD_BYTES)
    sink.abort()
    with pytest.raises(RecordingError) as error:encode_observation(replace(row,references=(('statement_id','x'*(padding+1)),)))
    assert error.value.code=='RECORDING_ARTIFACT'


@pytest.mark.parametrize('changes',[{'signal_id':'bad'},{'sequence':True},{'value_type':'real','value':float('inf')},
    {'physical_time':Fraction(1)}, {'references':(('a',1),('a',2))}, {'sequence':1}])
def test_recording_invalid_inputs_retain_codes(tmp_path,changes):
    sink=RecordingSink(tmp_path)
    with pytest.raises(RecordingError) as error:sink.append(replace(BASE,**changes))
    assert error.value.code==('RECORDING_ORDER' if type(changes.get('sequence')) is int and changes.get('sequence')==1 else 'RECORDING_ARTIFACT')
    assert sink.total_count==0
    sink.abort();assert not sink.path.exists()


def test_independent_recording_sinks_are_isolated(tmp_path):
    def run(offset):
        sink=RecordingSink(tmp_path,max_buffer_bytes=512)
        rows=[replace(BASE,sequence=i,value=i+offset,tick=i) for i in range(200)]
        for row in rows:sink.append(row)
        content=sink.finish().read_bytes();sink.abort()
        return content,reference_gzip(rows,512)
    with ThreadPoolExecutor(max_workers=4) as pool:
        for actual,expected in pool.map(run,range(4)):assert actual==expected


@pytest.mark.parametrize('operation',['write','close','raw_flush','fsync'])
def test_recording_io_failure_cleanup(tmp_path,monkeypatch,operation):
    sink=RecordingSink(tmp_path,max_buffer_bytes=64)
    def fail(*args,**kwargs):raise OSError('injected recording failure')
    with monkeypatch.context() as patch:
        if operation in ('write','close'):patch.setattr(sink._stream,operation,fail)
        elif operation=='fsync':patch.setattr('os.fsync',fail)
        else:
            class RawProxy:
                def __getattr__(self,name):return getattr(raw,name)
                flush=staticmethod(fail)
            raw=sink._raw;sink._raw=RawProxy()
        with pytest.raises(OSError,match='injected recording failure'):
            if operation=='write':sink.append(BASE)
            else:sink.append(BASE);sink.finish()
        if operation=='raw_flush':sink._raw=raw
    sink.abort();assert not sink.path.exists()
