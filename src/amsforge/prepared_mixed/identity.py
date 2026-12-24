# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Captured build identity for Python-owned prepared workers."""
import hashlib
from pathlib import Path
import sys

import amsforge


def _digest(path: Path) -> str:
    digest=hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda:stream.read(1024*1024),b''):
            digest.update(chunk)
    return digest.hexdigest()


def build_identity(kind: str) -> dict[str,str]:
    if type(kind) is not str or kind not in ('python','rust-hybrid'):
        raise ValueError('unknown prepared Python worker kind')
    root=Path(__file__).resolve().parents[1]
    return {
        'schema_version':'1.0',
        'kind':kind,
        'python_version':sys.version.split()[0],
        'amsforge_version':amsforge.__version__,
        'worker_sha256':_digest(Path(__file__).with_name('python_worker.py')),
        'job_worker_sha256':_digest(root/'project_job_worker.py'),
        'project_commands_sha256':_digest(root/'project_commands.py'),
    }
