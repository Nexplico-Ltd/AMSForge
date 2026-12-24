# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Verified native crossing refinement support and offline recorded identity."""
import copy
from fractions import Fraction
import math
import hashlib
import json
from pathlib import Path
import re

from amsforge.runtime.physical_time import time_record
from .shared import NgspiceLibraryError
from .storage import _BUILD_IDENTITY, _unique_object

_IDENTITY = {
    'schema_version': 1,
    'capability': 'accepted-crossing-refinement-v1',
    'upstream_revision': _BUILD_IDENTITY['upstream_revision'],
    'source_archive_sha256': _BUILD_IDENTITY['source_archive_sha256'],
    'storage_patch_sha256': _BUILD_IDENTITY['patch_sha256'],
    'discontinuity_patch_sha256': '93bdcae8b731ff40b2aedc20e6fd3f2c240e21aad549121944a1ad495b4030a3',
    'crossing_patch_sha256': '34b34bb1f0c0b0bcc70a8c6e33de07beda688739b490f1964ca2e505fe17fc83',
    'configure_args': _BUILD_IDENTITY['configure_args'],
}


def validate_crossing_evidence(block: object, *, library_sha256: str) -> dict[str, object]:
    """Validate recorded identity without accessing the original live library."""
    try:
        if type(block) is not dict or set(block) != {*_IDENTITY, 'library_sha256', 'manifest_sha256'}:
            raise ValueError('invalid crossing evidence fields')
        if type(block['schema_version']) is not int:
            raise ValueError('schema version must be an integer')
        for key, expected in _IDENTITY.items():
            if block[key] != expected:
                raise ValueError(f'unsupported crossing {key}')
        for key in ('library_sha256', 'manifest_sha256'):
            if type(block[key]) is not str or re.fullmatch('[0-9a-f]{64}', block[key]) is None:
                raise ValueError(f'invalid {key}')
        if block['library_sha256'] != library_sha256:
            raise ValueError('crossing library digest mismatch')
        return copy.deepcopy(block)
    except (ValueError, TypeError, RecursionError) as exc:
        raise NgspiceLibraryError(f'cannot verify ngspice crossing capability: {exc}') from exc


def verify_crossing_capability(library_path: Path) -> dict[str, object]:
    """Verify a dedicated binary and its exact downstream patch identity."""
    try:
        library = Path(library_path).resolve(strict=True)
        raw = Path(str(library)+'.crossing.json').read_bytes()
        metadata = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique_object)
        if type(metadata) is not dict or set(metadata) != {*_IDENTITY, 'library_sha256'}:
            raise ValueError('invalid crossing sidecar fields')
        digest = hashlib.sha256()
        with library.open('rb') as stream:
            for chunk in iter(lambda: stream.read(1024*1024), b''):
                digest.update(chunk)
        return validate_crossing_evidence(
            {**metadata, 'manifest_sha256': hashlib.sha256(raw).hexdigest()},
            library_sha256=digest.hexdigest())
    except (OSError, UnicodeError, ValueError, TypeError, RuntimeError) as exc:
        raise NgspiceLibraryError(f'cannot verify ngspice crossing capability: {exc}') from exc


CROSSING_RESOLUTION = Fraction(1, 10**16)


def crossing_endpoint(setting) -> dict[str, object]:
    """Record the immutable Schmitt configuration of one native monitor."""
    return {'bridge_id': setting.bridge_id, 'node': setting.node,
            'threshold_volts': setting.threshold_volts,
            'hysteresis_volts': setting.hysteresis_volts,
            'edge_direction': setting.edge_direction}


def validate_crossing_refinement(block: object, *, library_sha256: str,
                                  endpoints: list[dict] | None = None) -> dict:
    """Validate optional recorded refinement and, when supplied, its inventory."""
    try:
        if type(block) is not dict or set(block) != {
                'schema_version', 'strategy', 'resolution_seconds', 'endpoints', 'capability'}:
            raise ValueError('invalid crossing refinement fields')
        if block['schema_version'] != '1.0' or block['strategy'] != 'native-bisection-before-accept-v1':
            raise ValueError('unsupported crossing refinement strategy')
        resolution=block['resolution_seconds']
        if (type(resolution) is not dict or set(resolution) != {'numerator', 'denominator'} or
                any(type(value) is not int for value in resolution.values()) or
                resolution != time_record(CROSSING_RESOLUTION)):
            raise ValueError('invalid crossing refinement resolution')
        rows=block['endpoints']
        if type(rows) is not list or not 1 <= len(rows) <= 64:
            raise ValueError('invalid crossing endpoint count')
        ids=set()
        for row in rows:
            if type(row) is not dict or set(row) != {
                    'bridge_id', 'node', 'threshold_volts', 'hysteresis_volts', 'edge_direction'}:
                raise ValueError('invalid crossing endpoint fields')
            for name in ('bridge_id', 'node'):
                if type(row[name]) is not str or not row[name] or '\x00' in row[name]:
                    raise ValueError('invalid crossing endpoint identity')
                row[name].encode('utf-8')
            if row['bridge_id'] in ids:
                raise ValueError('duplicate crossing bridge identity')
            ids.add(row['bridge_id'])
            if any(type(row[name]) not in (int, float) or not math.isfinite(row[name])
                   for name in ('threshold_volts', 'hysteresis_volts')):
                raise ValueError('invalid crossing threshold or hysteresis')
            if row['hysteresis_volts'] < 0 or row['edge_direction'] not in ('rising', 'falling', 'both'):
                raise ValueError('invalid crossing Schmitt configuration')
        validate_crossing_evidence(block['capability'], library_sha256=library_sha256)
        if endpoints is not None and rows != endpoints:
            raise ValueError('crossing endpoint inventory differs from captured configuration')
        return copy.deepcopy(block)
    except (ValueError, TypeError, OverflowError, RecursionError, UnicodeError) as exc:
        raise NgspiceLibraryError(f'cannot verify ngspice crossing refinement: {exc}') from exc


def captured_crossing_endpoints(config) -> list[dict]:
    """Derive the required inventory from captured backend and bridge records."""
    bridges={bridge.channel: bridge for bridge in config.bridges if bridge.direction=='a2d'}
    return [{'bridge_id': bridges[e.channel].id, 'node': e.node,
             'threshold_volts': bridges[e.channel].threshold,
             'hysteresis_volts': bridges[e.channel].hysteresis,
             'edge_direction': bridges[e.channel].edge_direction}
            for e in config.a2d_endpoints if e.observation=='model_output']
