#!/usr/bin/env python3
# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Write the ngspice build-identity manifests (mirrors docker/ngspice/build.sh)."""
import hashlib
import json
import sys
from pathlib import Path

library = Path(sys.argv[1]).resolve(strict=True)
lock = json.loads(Path(sys.argv[2]).read_text(encoding='utf-8'))
patch_sha256 = hashlib.sha256(Path(sys.argv[3]).read_bytes()).hexdigest()
library_sha256 = hashlib.sha256(library.read_bytes()).hexdigest()
manifest = {
    'schema_version': lock['schema_version'], 'capability': lock['capability'],
    'upstream_revision': lock['upstream_revision'],
    'source_archive_sha256': lock['source_archive_sha256'],
    'patch_sha256': patch_sha256, 'configure_args': lock['configure_args'],
    'library_sha256': library_sha256,
}
Path(str(library) + '.storage.json').write_text(
    json.dumps(manifest, sort_keys=True, indent=2) + '\n', encoding='utf-8')
discontinuity = {
    'schema_version': 1, 'capability': 'external-discontinuity-v1',
    'upstream_revision': lock['upstream_revision'],
    'source_archive_sha256': lock['source_archive_sha256'],
    'storage_patch_sha256': lock['patch_sha256'],
    'discontinuity_patch_sha256': lock['discontinuity_patch_sha256'],
    'configure_args': lock['configure_args'], 'library_sha256': library_sha256,
}
Path(str(library) + '.discontinuity.json').write_text(
    json.dumps(discontinuity, sort_keys=True, indent=2) + '\n', encoding='utf-8')
crossing = {**discontinuity, 'capability': 'accepted-crossing-refinement-v1',
            'crossing_patch_sha256': lock['crossing_patch_sha256']}
Path(str(library) + '.crossing.json').write_text(
    json.dumps(crossing, sort_keys=True, indent=2) + '\n', encoding='utf-8')
