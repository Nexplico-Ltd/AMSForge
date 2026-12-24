# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Strict immutable ngspice execution precision, separate from bridge semantics."""
from dataclasses import dataclass
import json
import math


@dataclass(frozen=True, slots=True)
class NgspiceSolverPrecision:
    reltol: float
    abstol: float
    vntol: float

    def __post_init__(self):
        for name in ('reltol', 'abstol', 'vntol'):
            value = getattr(self, name)
            try:
                valid = type(value) in (int, float) and math.isfinite(value) and value > 0
            except OverflowError:
                valid = False
            if not valid or name == 'reltol' and value >= 1:
                raise ValueError(f'{name}: expected positive finite precision'+(' below one' if name == 'reltol' else ''))
            object.__setattr__(self, name, float(value))

    def options(self) -> dict[str, float]:
        return {name: getattr(self, name) for name in ('reltol', 'abstol', 'vntol')}


def _object(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError(f'solver profile: duplicate key {key}')
        value[key] = item
    return value


def parse_solver_profile(content: bytes) -> NgspiceSolverPrecision:
    try:
        value = json.loads(content.decode('utf-8'), object_pairs_hook=_object)
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError(f'solver profile: invalid JSON: {exc}') from exc
    if type(value) is not dict or set(value) != {'schema_version','backend','options'}:
        raise ValueError('solver profile: invalid root fields')
    if value['schema_version'] != '1.0' or value['backend'] != 'ngspice':
        raise ValueError('solver profile: unsupported schema/backend')
    options = value['options']
    if type(options) is not dict or set(options) != {'reltol','abstol','vntol'}:
        raise ValueError('solver profile: exactly reltol, abstol, and vntol are required')
    return NgspiceSolverPrecision(**options)
