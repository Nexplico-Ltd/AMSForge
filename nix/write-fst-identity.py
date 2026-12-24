#!/usr/bin/env python3
# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Write share/fst-identity.json (mirrors docker/toolchain/build-libfst.sh)."""
import hashlib
import json
import sys
from pathlib import Path

prefix, lock, helpers = map(Path, sys.argv[1:4])


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


identity = {'schema_version': '1.0', 'source': json.loads(lock.read_text()),
            'profile': 'single-thread-lz4-fixed-header-v1', 'flush_interval_values': 4096,
            'files': {name: digest(prefix / name) for name in (
                'lib/libfst.so.1', 'bin/amsforge-fst-writer', 'bin/amsforge-fst-read', 'share/LICENSE')},
            'helper_sources': {name: digest(helpers / name) for name in ('writer.c', 'reader.c')}}
(prefix / 'share/fst-identity.json').write_text(json.dumps(identity, sort_keys=True, indent=2) + '\n')
