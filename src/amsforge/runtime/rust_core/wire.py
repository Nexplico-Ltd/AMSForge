# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Lossless, strict numeric transport independent of public artifact formatting."""
import json
import math
import re
import struct

_INTEGER = re.compile(r'(?:0|-?[1-9a-f][0-9a-f]*)\Z')
_REAL = re.compile(r'[0-9a-f]{16}\Z')


def _encode(value):
    if type(value) is int:
        return {'$integer': format(value, 'x')}
    if type(value) is float:
        if not math.isfinite(value): raise ValueError('Nonfinite wire real.')
        return {'$real': struct.pack('>d', value).hex()}
    if value is None or type(value) in (str, bool): return value
    if type(value) in (list, tuple): return [_encode(v) for v in value]
    if type(value) is dict and all(type(k) is str and not k.startswith('$') for k in value):
        return {k: _encode(v) for k, v in value.items()}
    raise ValueError('Unsupported wire value or reserved key.')


def encode_wire(value: object) -> bytes:
    return json.dumps(_encode(value), sort_keys=True, ensure_ascii=False,
                      allow_nan=False, separators=(',', ':')).encode('utf-8')


def _pairs(pairs):
    out = {}
    for key, value in pairs:
        if key in out: raise ValueError('Duplicate wire key.')
        out[key] = value
    if any(k.startswith('$') for k in out):
        if set(out) == {'$integer'} and type(out['$integer']) is str and _INTEGER.fullmatch(out['$integer']):
            return int(out['$integer'], 16)
        if set(out) == {'$real'} and type(out['$real']) is str and _REAL.fullmatch(out['$real']):
            value = struct.unpack('>d', bytes.fromhex(out['$real']))[0]
            if math.isfinite(value): return value
        raise ValueError('Invalid wire numeric tag.')
    return out


def decode_numeric(raw: object) -> int | float:
    """Decode one already parsed numeric tag without a JSON round trip.

    The enclosing strict JSON reader must have rejected duplicate keys first.
    """
    if type(raw) is not dict or len(raw) != 1:
        raise ValueError('Invalid wire numeric tag.')
    value = _pairs(raw.items())
    if type(value) not in (int, float):
        raise ValueError('Invalid wire numeric tag.')
    return value


def _number(value): raise ValueError('Wire numbers must be tagged.')


def decode_wire(content: bytes) -> object:
    return json.loads(content, object_pairs_hook=_pairs, parse_int=_number,
                      parse_float=_number, parse_constant=_number)
