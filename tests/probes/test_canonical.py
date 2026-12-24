# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import pytest


def test_typed_canonical_bytes_are_stable_and_distinguish_numbers():
    from amsforge.probes.canonical import canonical_bytes,semantic_digest
    assert canonical_bytes({'b':2,'a':1}) == canonical_bytes({'a':1,'b':2})
    assert canonical_bytes(1) != canonical_bytes(1.0)
    assert canonical_bytes(-0.0) == canonical_bytes(0.0)
    assert semantic_digest('signal',1) != semantic_digest('plan',1)
    assert b'\\u' not in canonical_bytes('\u03bb')
    with pytest.raises(ValueError): canonical_bytes(float('nan'))
