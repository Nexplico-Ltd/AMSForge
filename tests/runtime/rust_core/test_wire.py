# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
import json
import struct
import pytest


def test_wire_preserves_large_integer_and_real_bits():
    from amsforge.runtime.rust_core.wire import encode_wire, decode_wire
    values = [1 << 100, -(1 << 31), 0.0, -0.0, float.fromhex('0x0.0000000000001p-1022'), 'Δ', None, True]
    result = decode_wire(encode_wire(values))
    for a, b in zip(values, result):
        assert type(a) is type(b)
        assert struct.pack('>d', a) == struct.pack('>d', b) if type(a) is float else a == b
    assert encode_wire(values) == encode_wire(values)


@pytest.mark.parametrize('bad', [b'{"$integer":"00"}', b'{"$integer":"-0"}', b'{"$real":"7ff0000000000000"}',
                                b'{"$real":"800000000000000"}', b'{"$unknown":"1"}', b'{"$integer":"1","x":0}',
                                b'1', b'{"x":true,"x":false}'])
def test_wire_rejects_malformed_and_noncanonical_values(bad):
    from amsforge.runtime.rust_core.wire import decode_wire
    with pytest.raises(ValueError): decode_wire(bad)


@pytest.mark.parametrize('value', [float('nan'), float('inf'), {'$real':'fake'}, {1:'bad'}])
def test_wire_rejects_invalid_python_values(value):
    from amsforge.runtime.rust_core.wire import encode_wire
    with pytest.raises(ValueError): encode_wire(value)


@pytest.mark.parametrize(('raw', 'expected'), [
    ({'$integer': '0'}, 0),
    ({'$integer': '-80000000'}, -(1 << 31)),
    ({'$integer': '10000000000000000000000000'}, 1 << 100),
    ({'$real': '8000000000000000'}, -0.0),
    ({'$real': '0000000000000001'}, float.fromhex('0x0.0000000000001p-1022')),
])
def test_decoded_numeric_tag_preserves_exact_value(raw, expected):
    from amsforge.runtime.rust_core.wire import decode_numeric
    actual = decode_numeric(raw)
    assert type(actual) is type(expected)
    if type(expected) is float:
        assert struct.pack('>d', actual) == struct.pack('>d', expected)
    else:
        assert actual == expected


@pytest.mark.parametrize('raw', [
    None, True, 1, 1.0, '1', [], {}, {'plain': '1'},
    {'$integer': '00'}, {'$integer': '-0'}, {'$integer': True},
    {'$integer': 'A'}, {'$integer': '1', 'extra': '0'},
    {'$integer': {'$integer': '1'}}, {'$real': '7ff0000000000000'},
    {'$real': '7ff8000000000000'}, {'$real': '800000000000000'},
    {'$unknown': '1'},
])
def test_decoded_numeric_tag_rejects_noncanonical_or_nonnumeric_values(raw):
    from amsforge.runtime.rust_core.wire import decode_numeric
    with pytest.raises(ValueError):
        decode_numeric(raw)
