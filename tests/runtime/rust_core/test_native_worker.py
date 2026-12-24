# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Native executable discovery and identity never use the optional extension."""
import hashlib
import json
from pathlib import Path
import pytest


def executable(tmp_path, **changes):
    metadata = dict(implementation='native-worker', distribution_version='0.4.0',
        core_source_sha256='a'*64, worker_source_sha256='b'*64, worker_cargo_lock_sha256='c'*64,
        core_cargo_lock_sha256='d'*64, dependency_inventory_sha256='e'*64,
        rustc='rustc 1.75.0 (test)', cargo='cargo 1.75.0 (test)', target='x86_64-unknown-linux-gnu',
        profile='release', rustflags='', rustc_verbose='rustc 1.75.0', compiler_pin_matches=True,
        runtime_qualified=False)
    metadata.update(changes)
    path = tmp_path / 'amsforge-cosim-worker'
    path.write_text("#!/bin/sh\nif [ \"$1\" != --identity ]; then exit 2; fi\ncat <<'IDENTITY'\n" + json.dumps(metadata) + '\nIDENTITY\n')
    path.chmod(0o755)
    return path, metadata


def test_discovery_and_identity_need_no_extension(tmp_path, monkeypatch):
    import builtins
    path, metadata = executable(tmp_path)
    original = builtins.__import__
    def checked(name, *args, **kwargs):
        if name.startswith('amsforge_rust_runtime'):
            raise AssertionError('native discovery imported PyO3')
        return original(name, *args, **kwargs)
    monkeypatch.setattr(builtins, '__import__', checked)
    from amsforge.runtime.rust_core import native_worker
    monkeypatch.setenv('AMSFORGE_NATIVE_COSIM_WORKER', str(path))
    assert native_worker.resolve_executable() == path
    identity = native_worker.identity(path)
    assert identity == dict(schema_version='2.0', engine='rust', implementation='native-worker',
        distribution_version='0.4.0', worker_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        core_source_sha256='a'*64)
    assert native_worker.build_identity(path) == metadata


@pytest.mark.parametrize('change', [dict(compiler_pin_matches=False), dict(target='unknown'),
    dict(core_source_sha256='bad'), dict(extra='unexpected'), dict(implementation='pyo3')])
def test_unusable_native_identity_fails_without_fallback(tmp_path, change):
    from amsforge.runtime.rust_core import native_worker
    path, _ = executable(tmp_path, **change)
    with pytest.raises(ValueError):
        native_worker.identity(path)


def test_explicit_missing_worker_never_uses_path_fallback(tmp_path, monkeypatch):
    from amsforge.runtime.rust_core import native_worker
    executable(tmp_path)
    monkeypatch.setenv('PATH', str(tmp_path))
    monkeypatch.setenv('AMSFORGE_NATIVE_COSIM_WORKER', str(tmp_path / 'missing'))
    with pytest.raises((ValueError, FileNotFoundError)):
        native_worker.resolve_executable()


def test_identity_snapshot_timeout_is_limited_by_remaining_job_budget(tmp_path,monkeypatch):
    import subprocess
    import time
    import amsforge.runtime.rust_core.native_worker as native_worker
    seen={}
    monkeypatch.setattr(time,'monotonic',lambda:100.0)
    monkeypatch.setattr(native_worker,'snapshot',lambda path,timeout:seen.update(path=path,timeout=timeout) or 'identity')
    assert native_worker.snapshot_before_deadline(tmp_path/'worker',102.0,reserve=.5)=='identity'
    assert seen=={'path':tmp_path/'worker','timeout':1.5}
    monkeypatch.setattr(native_worker,'snapshot',lambda path,timeout:(_ for _ in ()).throw(subprocess.TimeoutExpired(path,timeout)))
    with pytest.raises(TimeoutError,match='whole-job deadline'):
        native_worker.snapshot_before_deadline(tmp_path/'worker',102.0,reserve=.5)


def test_no_identity_probe_starts_when_job_budget_is_spent(tmp_path,monkeypatch):
    import time
    import amsforge.runtime.rust_core.native_worker as native_worker
    called=[]
    monkeypatch.setattr(time,'monotonic',lambda:100.0)
    monkeypatch.setattr(native_worker,'snapshot',lambda *args,**kwargs:called.append(True))
    with pytest.raises(TimeoutError):
        native_worker.snapshot_before_deadline(tmp_path/'worker',100.5,reserve=.5)
    assert not called


def test_native_command_has_exactly_one_supervisor_placeholder(tmp_path):
    from amsforge.runtime.rust_core import native_worker
    args = native_worker.command(tmp_path / 'worker', tmp_path / 'prepared.json',
                                 tmp_path / 'result', tmp_path / 'terminal.json')
    assert args == (str(tmp_path / 'worker'), 'run', '--bundle', str(tmp_path / 'prepared.json'),
                    '--result', str(tmp_path / 'result'), '--record', str(tmp_path / 'terminal.json'),
                    '--supervisor-fd', '{supervisor_fd}')


def test_identity_timeout_cleans_descendant_processes(tmp_path):
    import os
    import subprocess
    import time
    from amsforge.runtime.rust_core import native_worker
    path = tmp_path / 'worker'
    child_file = tmp_path / 'child.pid'
    import shlex
    path.write_text('#!/bin/sh\n/bin/sleep 30 &\nchild=$!\necho "$child" > ' + shlex.quote(str(child_file)) +
                    '\ntrap \'kill "$child" 2>/dev/null; wait "$child"; exit 1\' TERM INT\nwait "$child"\n')
    path.chmod(0o755)
    try:
        with pytest.raises(subprocess.TimeoutExpired):
            native_worker.snapshot(path, timeout=.3)
        pid = int(child_file.read_text())
        deadline = time.monotonic()+2
        while Path(f'/proc/{pid}').exists() and time.monotonic() < deadline:
            time.sleep(.01)
        assert not Path(f'/proc/{pid}').exists()
    finally:
        if child_file.exists():
            try: os.kill(int(child_file.read_text()), 9)
            except ProcessLookupError: pass
