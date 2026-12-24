# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Parent revalidation respects the supervised worker's terminal outcome."""
from types import SimpleNamespace
import pytest


def test_expired_native_worker_skips_identity_revalidation(monkeypatch):
    import amsforge.project_commands as commands
    import amsforge.runtime.rust_core.native_worker as native_worker
    monkeypatch.setattr(native_worker,'snapshot_before_deadline',
        lambda *args,**kwargs:(_ for _ in ()).throw(AssertionError('identity subprocess started')))
    selected=SimpleNamespace(executable='/worker',engine={'worker_sha256':'a'},build={'rustc':'pinned'})
    outcome=SimpleNamespace(exit_code=0,deadline_expired=True,cancelled=False,
        descendants_reaped=True,descendant_failure=False)
    with pytest.raises(ValueError,match='worker did not finish safely'):
        commands._revalidate_native_worker(selected.executable,selected,outcome,deadline=100.0)
