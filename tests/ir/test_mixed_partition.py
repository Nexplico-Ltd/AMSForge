# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from dataclasses import replace
import pytest
from tests.ir.test_mixed_ir import build
from amsforge.ir.partition import partition_mixed_ir
from amsforge.ir.validate import IRValidationError


def test_partition_preserves_ids_and_spans():
    module = build()
    parts = partition_mixed_ir(module)
    assert parts.analog.ports == ('out',)
    assert parts.event.ports == ()
    assert parts.analog.analog_processes[0] is module.analog_processes[0]
    assert parts.event.event_processes[0] is module.event_processes[0]
    assert {d.name for d in parts.event.declarations} == {'sense', 'reacted'}
    assert {d.name for d in parts.analog.declarations} == {'out', 'conductance'}
    assert parts.a2d[0].target == 'sense'
    assert parts.d2a[0].value_map == ((0, 0), (1, -1.8))


def test_projection_rejects_invalid_ir():
    module = build()
    with pytest.raises(IRValidationError):
        partition_mixed_ir(replace(module, bridges=()))
