# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Strict execution precision inputs; no compiler semantics are involved."""
import importlib
import json
import pytest


def parser():
    return importlib.import_module('amsforge.backends.ngspice.solver_profile').parse_solver_profile


def profile(**options):
    return json.dumps(dict(schema_version='1.0', backend='ngspice', options=dict(reltol=1e-6, abstol=1e-12, vntol=1e-9, **options))).encode()


def test_strict_profile_schema():
    p = parser()(profile())
    assert p.options() == dict(reltol=1e-6, abstol=1e-12, vntol=1e-9)
    from amsforge.backends.ngspice.cosim_config import NgspiceCosimConfig
    from fractions import Fraction
    config = NgspiceCosimConfig((), (), Fraction(1, 10**12), 1, solver_precision=p)
    assert config.solver_precision == p
    p.options()['reltol'] = 0.5
    assert p.reltol == 1e-6


@pytest.mark.parametrize('change', ['missing-root','unknown-root','backend','version','missing-option','unknown-option'])
def test_profile_fields_are_exact(change):
    value = json.loads(profile())
    if change == 'missing-root': del value['backend']
    elif change == 'unknown-root': value['extra'] = 1
    elif change == 'backend': value['backend'] = 'other'
    elif change == 'version': value['schema_version'] = '1.1'
    elif change == 'missing-option': del value['options']['abstol']
    else: value['options']['method'] = 'gear'
    with pytest.raises(ValueError): parser()(json.dumps(value).encode())


@pytest.mark.parametrize('name,token', [(n, v) for n in ('reltol','abstol','vntol') for v in ('true','"1e-6"','0','-1','NaN','Infinity','1e999','1e-999')] + [('reltol','1')])
def test_profile_numeric_boundaries(name, token):
    raw = profile().decode()
    import re
    raw = re.sub(r'("'+name+r'": )[^,}]+', lambda m: m[1]+token, raw)
    with pytest.raises(ValueError): parser()(raw.encode())


@pytest.mark.parametrize('raw', [b'{"schema_version":"1.0","schema_version":"1.0"}', b'{"schema_version":"1.0","backend":"ngspice","options":{"reltol":1e-6,"reltol":1e-6,"abstol":1e-12,"vntol":1e-9}}', b'[]', b'null', b'\xff'])
def test_profile_nested_duplicates(raw):
    with pytest.raises(ValueError): parser()(raw)


def test_deep_json_is_a_normal_profile_input_error():
    raw = b'[' * 10000 + b'0' + b']' * 10000
    with pytest.raises(ValueError, match='solver profile: invalid JSON'):
        parser()(raw)
