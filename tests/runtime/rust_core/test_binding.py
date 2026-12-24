# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Optional native binding rejects invalid programs before dispatch."""
import importlib
import json
import pytest

pytestmark = pytest.mark.rust_native


def runtime():
    return importlib.import_module('amsforge_rust_runtime')


def empty_program():
    return json.dumps(dict(protocol=4, schema='1.2', name='empty', declarations=[],
                           expressions=[], blocks=[], processes=[], spans=1)).encode()


def test_protocol_version():
    assert runtime().PROTOCOL_VERSION == 4
    assert runtime().Core(empty_program()).next_time() is None


@pytest.mark.parametrize('payload', [b'{}', b'{"protocol":1}', b'[]', b'null', b'{',
                                    empty_program().replace(b'"protocol": 4', b'"protocol": true')])
def test_invalid_program_is_rejected_before_execution(payload):
    with pytest.raises(ValueError):
        runtime().Core(payload)


def test_close_is_idempotent():
    core = runtime().Core(empty_program())
    core.close()
    core.close()
    with pytest.raises(ValueError, match='terminal'):
        core.advance(0)
