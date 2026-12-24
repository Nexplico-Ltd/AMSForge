# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Versioned typed canonical hashing, independent of presentation metadata."""
from dataclasses import fields, is_dataclass
from enum import Enum
import hashlib
import json
import math


def _typed(value):
    if value is None or type(value) in (str, bool):
        return value
    if type(value) is int:
        return {'integer': str(value)}
    if type(value) is float:
        if not math.isfinite(value):
            raise ValueError('canonical values must be finite')
        return {'real': (value if value else 0.0).hex()}
    if isinstance(value, Enum):
        return _typed(value.value)
    if is_dataclass(value):
        return {f.name: _typed(getattr(value,f.name)) for f in fields(value)}
    if isinstance(value, dict):
        if any(type(k) is not str for k in value):
            raise ValueError('canonical object keys must be strings')
        return {k: _typed(v) for k,v in value.items()}
    if isinstance(value, (tuple,list)):
        return [_typed(v) for v in value]
    raise ValueError(f'unsupported canonical type {type(value).__name__}')


def canonical_bytes(value: object) -> bytes:
    return json.dumps(_typed(value),sort_keys=True,ensure_ascii=False,
                      separators=(',',':'),allow_nan=False).encode('utf-8')


def semantic_digest(domain: str, value: object) -> str:
    return hashlib.sha256(canonical_bytes(('amsforge-probe',1,domain,value))).hexdigest()
