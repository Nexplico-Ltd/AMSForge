# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import pytest


def test_registry_freeze_and_registration_order():
    from amsforge.probes.operations import OperationRegistry,OperationDescriptor,standard_operations
    one=OperationDescriptor('one',('event_variable',),('event',))
    two=OperationDescriptor('two',('electrical_node',),('analog',))
    a=OperationRegistry();a.register(one);a.register(two)
    b=OperationRegistry();b.register(two);b.register(one)
    assert a.freeze().fingerprint==b.freeze().fingerprint
    with pytest.raises(ValueError): a.register(one)
    fresh=OperationRegistry();fresh.register(one)
    with pytest.raises(ValueError): fresh.register(one)
    assert standard_operations().get('voltage').kinds==('electrical_node',)


def test_operation_descriptor_rejects_unknown_kinds():
    from amsforge.probes.operations import OperationDescriptor
    with pytest.raises(ValueError):OperationDescriptor('bad',('unknown',),('event',))
