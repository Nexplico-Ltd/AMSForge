# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Verified native discontinuity support and offline recorded identity."""
import copy
import hashlib
import json
from pathlib import Path
import re

from .shared import NgspiceLibraryError
from .storage import _BUILD_IDENTITY, _unique_object

_IDENTITY = {
    'schema_version': 1,
    'capability': 'external-discontinuity-v1',
    'upstream_revision': _BUILD_IDENTITY['upstream_revision'],
    'source_archive_sha256': _BUILD_IDENTITY['source_archive_sha256'],
    'storage_patch_sha256': _BUILD_IDENTITY['patch_sha256'],
    'discontinuity_patch_sha256': '93bdcae8b731ff40b2aedc20e6fd3f2c240e21aad549121944a1ad495b4030a3',
    'configure_args': _BUILD_IDENTITY['configure_args'],
}


def validate_discontinuity_evidence(block: object, *, library_sha256: str) -> dict[str, object]:
    """Validate recorded identity without accessing the original live library."""
    try:
        if type(block) is not dict or set(block) != {*_IDENTITY, 'library_sha256', 'manifest_sha256'}:
            raise ValueError('invalid discontinuity evidence fields')
        if type(block['schema_version']) is not int:
            raise ValueError('schema version must be an integer')
        for key, expected in _IDENTITY.items():
            if block[key] != expected:
                raise ValueError(f'unsupported discontinuity {key}')
        for key in ('library_sha256', 'manifest_sha256'):
            if type(block[key]) is not str or re.fullmatch('[0-9a-f]{64}', block[key]) is None:
                raise ValueError(f'invalid {key}')
        if block['library_sha256'] != library_sha256:
            raise ValueError('discontinuity library digest mismatch')
        return copy.deepcopy(block)
    except (ValueError, TypeError, RecursionError) as exc:
        raise NgspiceLibraryError(f'cannot verify ngspice discontinuity capability: {exc}') from exc


def verify_discontinuity_capability(library_path: Path) -> dict[str, object]:
    """Verify a dedicated binary and its exact downstream patch identity."""
    try:
        library = Path(library_path).resolve(strict=True)
        raw = Path(str(library)+'.discontinuity.json').read_bytes()
        metadata = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique_object)
        if type(metadata) is not dict or set(metadata) != {*_IDENTITY, 'library_sha256'}:
            raise ValueError('invalid discontinuity sidecar fields')
        digest = hashlib.sha256()
        with library.open('rb') as stream:
            for chunk in iter(lambda: stream.read(1024*1024), b''):
                digest.update(chunk)
        return validate_discontinuity_evidence(
            {**metadata, 'manifest_sha256': hashlib.sha256(raw).hexdigest()},
            library_sha256=digest.hexdigest())
    except (OSError, UnicodeError, ValueError, TypeError, RuntimeError) as exc:
        raise NgspiceLibraryError(f'cannot verify ngspice discontinuity capability: {exc}') from exc
