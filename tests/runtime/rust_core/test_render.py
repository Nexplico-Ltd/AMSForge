# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Differential tests: native numeric rendering versus the Python JSON encoder."""
import json
import math
import random
import struct
import pytest
pytestmark=pytest.mark.rust_native


def native():
    from amsforge.runtime.rust_core.loader import load_runtime
    return load_runtime()


def python_text(value):
    return json.JSONEncoder(allow_nan=False).encode(value)


def bits_to_float(bits):
    return struct.unpack('>d',struct.pack('>Q',bits))[0]


EDGES=[0.0,-0.0,1.0,0.1,1/3,1e-4,1e-5,9.999999999999999e-5,1e15,9999999999999998.0,1e16,
       1.0000000000000002e16,1e22,1e21,5e-324,2.2250738585072014e-308,2.225073858507201e-308,
       1.7976931348623157e308,123456789.125,2.5e-10,float(2**53),float(2**53+2),float(2**63),
       float(2**-1022),float(2**-1074),0.30000000000000004,4.35,100.0,1e100,1e-100]


def test_edge_reals_match_python_repr():
    render=native()._render_float
    for value in EDGES+[-v for v in EDGES]:
        assert render(value)==python_text(value),value


def test_random_bit_patterns_match_python_repr():
    render=native()._render_float
    rng=random.Random(20261017)
    checked=0
    for _ in range(300_000):
        value=bits_to_float(rng.getrandbits(64))
        if not math.isfinite(value):continue
        assert render(value)==python_text(value),struct.pack('>d',value).hex()
        checked+=1
    assert checked>290_000


def test_random_decimal_magnitudes_match_python_repr():
    render=native()._render_float
    rng=random.Random(7)
    for _ in range(100_000):
        value=rng.choice((-1,1))*rng.random()*10.0**rng.randint(-30,30)
        assert render(value)==python_text(value),value


def test_naturals_match_python_str_including_beyond_machine_words():
    render=native()._render_natural
    for value in (0,1,9,10,2**31,2**32,2**63-1,2**63,2**64-1,2**64,2**64+1,10**40+12345,3**200):
        assert render(value)==str(value)


def test_nonfinite_reals_are_rejected():
    render=native()._render_float
    for value in (math.inf,-math.inf,math.nan):
        with pytest.raises(ValueError):render(value)


def test_exact_ties_between_shortest_candidates_round_half_even():
    render=native()._render_float
    rng=random.Random(11)
    for exponent in range(46,54):
        for _ in range(20_000):
            # Values whose exact expansion ends in 5 at the last shortest digit.
            value=(rng.getrandbits(exponent)+rng.choice((0.25,0.5,0.75,0.125,0.375)))*rng.choice((1,-1))
            assert render(value)==python_text(value),value
    for text in ('944134791248412.25','99056751816784.625','3410990262975.15625','1277197708307225.25'):
        value=float(text)
        assert render(value)==python_text(value),text
