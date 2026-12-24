# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""partition_mixed_ir is memoized per module object; results and errors are unchanged."""
from collections import OrderedDict
from dataclasses import replace

import pytest

from amsforge.ir import partition
from amsforge.ir.validate import IRValidationError
import amsforge.ir.validate as validate_module
from tests.ir.test_mixed_ir import build


@pytest.fixture
def validations(monkeypatch):
    """Empty cache and a count of validate_ir calls made by partitioning."""
    monkeypatch.setattr(partition, "_PARTITION_CACHE", OrderedDict())
    calls = []
    real = validate_module.validate_ir

    def counting(module, *args, **kwargs):
        calls.append(module)
        return real(module, *args, **kwargs)

    monkeypatch.setattr(validate_module, "validate_ir", counting)
    return calls


def test_repeated_partition_of_the_same_module_reuses_the_result(validations):
    module = build()
    first = partition.partition_mixed_ir(module)
    after_first = len(validations)
    assert after_first > 0
    second = partition.partition_mixed_ir(module)
    assert second is first
    assert len(validations) == after_first


def test_equal_but_distinct_modules_are_partitioned_separately(validations):
    a, b = build(), build()
    assert a is not b and a == b
    first = partition.partition_mixed_ir(a)
    second = partition.partition_mixed_ir(b)
    assert second is not first
    assert second == first


def test_invalid_modules_raise_every_time_and_are_never_cached(validations):
    broken = replace(build(), bridges=())
    validations.clear()
    with pytest.raises(IRValidationError):
        partition.partition_mixed_ir(broken)
    per_attempt = len(validations)
    assert per_attempt > 0
    with pytest.raises(IRValidationError):
        partition.partition_mixed_ir(broken)
    assert len(validations) == 2 * per_attempt
    assert not partition._PARTITION_CACHE


def test_cache_is_bounded_and_evicts_the_oldest_module(validations, monkeypatch):
    monkeypatch.setattr(partition, "_PARTITION_CACHE_SIZE", 2)
    modules = [build() for _ in range(3)]
    results = [partition.partition_mixed_ir(m) for m in modules]
    assert len(partition._PARTITION_CACHE) == 2
    assert partition.partition_mixed_ir(modules[2]) is results[2]
    assert partition.partition_mixed_ir(modules[0]) is not results[0]


def test_an_entry_for_a_different_object_with_the_same_id_is_ignored(validations):
    module, other = build(), build()
    partition._PARTITION_CACHE[id(module)] = (other, "stale")
    result = partition.partition_mixed_ir(module)
    assert result != "stale"
    assert result.analog.ports == ("out",)


def test_clearing_the_cache_lets_partitioned_modules_be_collected(monkeypatch):
    monkeypatch.setattr(partition, "_PARTITION_CACHE", OrderedDict())
    import gc
    from amsforge.ir.model import IRModule

    def partition_and_forget():
        module = build()
        partition.partition_mixed_ir(module)
        return id(module)

    module_id = partition_and_forget()
    gc.collect()
    assert any(type(v) is IRModule and id(v) == module_id for v in gc.get_objects()), \
        "the cache should keep the module alive until it is cleared"
    partition.clear_partition_cache()
    gc.collect()
    assert not partition._PARTITION_CACHE
    assert not any(type(v) is IRModule and id(v) == module_id for v in gc.get_objects())
