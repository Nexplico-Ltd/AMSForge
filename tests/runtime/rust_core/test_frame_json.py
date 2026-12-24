# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Reusable frame JSON decoding preserves strict input semantics."""
import json
import struct
import pytest


def reader():
    from amsforge.runtime.rust_core.physical_adapter import _FrameJSON
    return _FrameJSON()


@pytest.mark.parametrize(('raw','expected'),[
    (b'{"value":1,"time":{"numerator":1,"denominator":3}}',{'value':1,'time':{'numerator':1,'denominator':3}}),
    (b' [true,false,null,1.25] \r\n',[True,False,None,1.25]),
    ('{"name":"λ\u2028tail"}'.encode(),{'name':'λ\u2028tail'}),
    (b'{"escaped":"\\ud800"}',{'escaped':'\ud800'}),
    (json.dumps({'large':1<<2048}).encode(),{'large':1<<2048}),
])
def test_frame_reader_preserves_supported_json_values(raw,expected):
    assert reader().read(raw)==expected


@pytest.mark.parametrize('encoding',['utf-8','utf-8-sig','utf-16','utf-16-le','utf-16-be',
                                      'utf-32','utf-32-le','utf-32-be'])
def test_frame_reader_retains_existing_byte_encoding_detection(encoding):
    raw=' {"name":"λ","value":7} \r\n'.encode(encoding)
    assert reader().read(raw)=={'name':'λ','value':7}


@pytest.mark.parametrize('raw',[
    b'{"x":1,"x":1}', b'{"nested":{"time":0,"time":0}}',
    b'{"value":{"$integer":"1","$integer":"1"}}',
    b'{"value":{"$real":"0000000000000000","$real":"0000000000000000"}}',
    b'NaN',b'Infinity',b'-Infinity',b'{"value":NaN}',
    b'{"x":1} {"x":2}',b'{"x":1} trailing',b'{"x":"raw\nline"}',
    b'{"x":}',b'\xff',b'',
])
def test_warm_frame_reader_rejects_invalid_json_and_duplicate_keys(raw):
    decode=reader()
    assert decode.read(b'{"x":1}')=={'x':1}
    with pytest.raises(ValueError):decode.read(raw)
    assert decode.read(b'{"x":2}')=={'x':2}


def test_reused_reader_does_not_share_mutable_decoded_results():
    decode=reader()
    first=decode.read(b'{"values":[1,2]}')
    first['values'].append(3)
    assert decode.read(b'{"values":[1,2]}')=={'values':[1,2]}


def test_frame_reader_preserves_negative_zero_bits():
    value=reader().read(b'{"value":-0.0}')['value']
    assert struct.pack('>d',value)==bytes.fromhex('8000000000000000')


@pytest.mark.rust_native
def test_real_split_frames_construct_one_strict_decoder_each(monkeypatch):
    from fractions import Fraction
    from tests.runtime.rust_core.test_lower import build
    import amsforge.runtime.rust_core.physical_adapter as adapter
    from amsforge.runtime.physical_time import CosimConfig
    module=build('module m; integer clk,x,y,z,unused; initial begin x=1; y=2; z=3; end always @(posedge clk) unused=1; endmodule')
    session=adapter.RustPhysicalSession(module,CosimConfig(Fraction(1),Fraction(2)),())
    monkeypatch.setattr(adapter,'_MAX_RECORDS',2)
    monkeypatch.setattr(adapter,'_MAX_DISPATCHES',1)
    original_parse=session._parse
    original_decoder=json.JSONDecoder
    constructions=[]
    active=False
    def construct(*args,**kwargs):
        if active:constructions[-1]+=1
        return original_decoder(*args,**kwargs)
    def parse(batch):
        nonlocal active
        constructions.append(0);active=True
        try:return original_parse(batch)
        finally:active=False
    monkeypatch.setattr(adapter.json,'JSONDecoder',construct)
    monkeypatch.setattr(session,'_parse',parse)
    try:
        session.drain_at(Fraction(0))
        assert {name:session.state[name] for name in ('x','y','z')}=={'x':1,'y':2,'z':3}
        assert len(constructions)>=2
        assert all(count==1 for count in constructions)
    finally:
        session.close()


@pytest.mark.parametrize('encoding',['utf-8','utf-8-sig','utf-16','utf-16-le','utf-16-be',
                                      'utf-32','utf-32-le','utf-32-be'])
def test_frame_reader_preserves_surrogatepass_for_literal_encoded_surrogates(encoding):
    from amsforge.runtime.rust_core.physical_adapter import _json
    raw='{"value":"\ud800"}'.encode(encoding,'surrogatepass')
    expected={'value':'\ud800'}
    assert reader().read(raw)==expected
    assert _json(raw)==expected
