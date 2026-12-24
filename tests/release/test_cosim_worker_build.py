# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Native worker builds never disguise a development compiler as qualified."""
import pytest


def test_native_build_preserves_existing_output(tmp_path):
    from scripts.release.build_cosim_worker import build_worker
    output=tmp_path/'output';output.mkdir();(output/'keep').write_text('preserve')
    with pytest.raises(ValueError):build_worker(output)
    assert (output/'keep').read_text()=='preserve'


def test_native_build_rejects_stale_executable_identity():
    from scripts.release.build_cosim_worker import verify_identity
    with pytest.raises(ValueError, match='identity'):
        verify_identity(dict(compiler_pin_matches=True, profile='release', target='x86_64-unknown-linux-gnu',
                             rustc='rustc 1.75.0', cargo='cargo 1.75.0', worker_source_sha256='0'*64,
                             core_source_sha256='0'*64, worker_cargo_lock_sha256='0'*64,
                             core_cargo_lock_sha256='0'*64),
                        dict(rustc='rustc 1.75.0', cargo='cargo 1.75.0'))
