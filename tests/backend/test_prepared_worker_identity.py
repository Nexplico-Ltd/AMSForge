# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Prepared worker evidence binds the selected Python worker implementation."""
import hashlib
from pathlib import Path


def test_build_identity_hashes_worker_and_execution_coordinator():
    from amsforge.prepared_mixed.identity import build_identity
    import amsforge.prepared_mixed.python_worker as worker
    import amsforge.project_job_worker as job_worker
    import amsforge.project_commands as commands

    identity=build_identity('python')
    assert identity['kind']=='python'
    assert identity['worker_sha256']==hashlib.sha256(Path(worker.__file__).read_bytes()).hexdigest()
    assert identity['job_worker_sha256']==hashlib.sha256(Path(job_worker.__file__).read_bytes()).hexdigest()
    assert identity['project_commands_sha256']==hashlib.sha256(Path(commands.__file__).read_bytes()).hexdigest()
