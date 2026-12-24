# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Verify the dedicated ngspice binary before enabling bounded output storage."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re

from .shared import NgspiceLibraryError

# Package the frozen build identity so verification also works outside a checkout.
_BUILD_IDENTITY = {
    'schema_version': 1,
    'capability': 'circuit-scoped-save-none-v2',
    'upstream_revision': '80d22fc802557f8068d83637be905e1536e1c2a4',
    'source_archive_sha256': 'bb906feedef965b08937d779c510d0db6a8a1cbcc28b3ea3e53db70ab520921d',
    'patch_sha256': '903de3574860deb8f2b27a7466ac38931ffbd2cda08abec211022a1be5537b03',
    'configure_args': [
        '--prefix=/opt/amsforge/tools/ngspice-storage', '--with-ngshared', '--without-x',
        '--with-readline=no', '--enable-xspice', '--enable-osdi', '--enable-klu',
    ],
}


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f'duplicate manifest key {key!r}')
        result[key] = value
    return result


def verify_storage_capability(library_path: Path) -> dict[str, object]:
    """Return verified build evidence or fail before a bounded native run starts."""
    try:
        library = Path(library_path).resolve(strict=True)
        manifest_path = Path(str(library) + '.storage.json')
        raw = manifest_path.read_bytes()
        metadata = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique_object)
        if not isinstance(metadata, dict) or set(metadata) != {*_BUILD_IDENTITY, 'library_sha256'}:
            raise ValueError('storage manifest must have exactly the supported fields')
        if type(metadata['schema_version']) is not int:
            raise ValueError('storage schema version must be an integer')
        for field, expected in _BUILD_IDENTITY.items():
            if metadata[field] != expected:
                raise ValueError(f'unsupported storage {field}')
        digest = metadata['library_sha256']
        if not isinstance(digest, str) or re.fullmatch(r'[0-9a-f]{64}', digest) is None:
            raise ValueError('library SHA-256 must be a lowercase hexadecimal digest')
        actual = hashlib.sha256()
        with library.open('rb') as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b''):
                actual.update(block)
        if actual.hexdigest() != digest:
            raise ValueError('storage manifest library digest does not match the binary')
        return {**metadata, 'manifest_sha256': hashlib.sha256(raw).hexdigest()}
    except (OSError, UnicodeError, ValueError, TypeError, RuntimeError) as exc:
        raise NgspiceLibraryError(f'cannot verify ngspice bounded-storage capability: {exc}') from exc
