# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Native defaults preserve frozen reference overrides and reject conflicts."""
import pytest


@pytest.mark.parametrize('backend,engine,want', [
    (None,None,('rust-native','rust')),
    (None,'python',('python','python')),
    (None,'rust',('rust-native','rust')),
    ('python',None,('python','python')),
    ('python','python',('python','python')),
    ('rust-hybrid',None,('rust-hybrid','rust')),
    ('rust-hybrid','rust',('rust-hybrid','rust')),
    ('rust-native',None,('rust-native','rust')),
    ('rust-native','rust',('rust-native','rust')),
])
def test_backend_engine_matrix(backend,engine,want):
    from amsforge.runtime.cosim_backend import resolve_cosim_backend
    result=resolve_cosim_backend(backend,engine,mixed=True)
    assert (result.kind,result.event_engine)==want


@pytest.mark.parametrize('backend,engine', [
    ('python','rust'),('rust-hybrid','python'),('rust-native','python'),
    ('rust',None),('',None),(True,None),(None,'auto'),(None,False),
])
def test_backend_conflicts_are_not_fallbacks(backend,engine):
    from amsforge.runtime.cosim_backend import resolve_cosim_backend
    with pytest.raises(ValueError):
        resolve_cosim_backend(backend,engine,mixed=True)


@pytest.mark.parametrize('backend',['python','rust-hybrid','rust-native'])
def test_explicit_worker_selector_requires_mixed_project(backend):
    from amsforge.runtime.cosim_backend import resolve_cosim_backend
    with pytest.raises(ValueError,match='mixed'):
        resolve_cosim_backend(backend,None,mixed=False)


def test_event_only_default_is_preserved():
    from amsforge.runtime.cosim_backend import resolve_cosim_backend
    result=resolve_cosim_backend(None,None,mixed=False)
    assert (result.kind,result.event_engine)==('event-only','rust')
