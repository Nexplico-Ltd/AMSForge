# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Strict JSON and single-read, regular-file artifact capture."""
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path

from .model import CapturedArtifact, VerificationError


def require(condition, label):
    if not condition:
        raise VerificationError(label)


def finite(value, label):
    require(type(value) in (int, float), f'{label}: expected finite number')
    try:
        require(math.isfinite(value), f'{label}: nonfinite number')
    except OverflowError as exc:
        raise VerificationError(f'{label}: number out of range') from exc
    return value


def exact_time(value, label):
    require(type(value) is dict and set(value)=={'numerator','denominator'} and
            all(type(v) is int for v in value.values()) and value['denominator']>0,
            f'{label}: invalid rational time')
    time=Fraction(**value)
    require(time>=0, f'{label}: negative time')
    return time


def strict_json(content: bytes, label: str) -> object:
    def pairs(items):
        result={}
        for key,value in items:
            require(key not in result, f'{label}: duplicate JSON key {key}')
            result[key]=value
        return result
    def invalid(value):
        raise VerificationError(f'{label}: nonfinite JSON {value}')
    def floating(value):
        return finite(float(value),label)
    try:
        return json.loads(content.decode('utf-8'), object_pairs_hook=pairs,
                          parse_constant=invalid, parse_float=floating)
    except (UnicodeError, json.JSONDecodeError, RecursionError, OverflowError) as exc:
        raise VerificationError(f'{label}: invalid JSON: {exc}') from exc


def canonical_json(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False,
                       ensure_ascii=False)+'\n').encode('utf-8')


def capture(root: Path, name: str) -> CapturedArtifact:
    relative=Path(name)
    require(not relative.is_absolute() and '..' not in relative.parts and relative.parts,
            f'{name}: unsafe artifact path')
    path=Path(root)
    for component in relative.parts:
        path=path/component
        require(not path.is_symlink(),f'{name}: symlink artifact is unsupported')
    require(path.is_file(),f'{name}: missing regular artifact; rerun with CDR input evidence')
    content=path.read_bytes()
    return CapturedArtifact(name, content, hashlib.sha256(content).hexdigest())


def records(content: bytes, label: str) -> tuple[dict, ...]:
    rows=[]
    for index,line in enumerate(content.splitlines(),1):
        row=strict_json(line,f'{label}:{index}')
        require(type(row) is dict,f'{label}:{index}: expected object')
        rows.append(row)
    require(rows,f'{label}: empty observations')
    return tuple(rows)
