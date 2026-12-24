# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Resolve worker ownership without importing or silently changing engines."""
from dataclasses import dataclass
from .event_engine import resolve_event_engine


@dataclass(frozen=True, slots=True)
class CosimBackend:
    kind: str
    event_engine: str


def resolve_cosim_backend(backend: str | None, event_engine: str | None, *, mixed: bool) -> CosimBackend:
    if type(mixed) is not bool:
        raise ValueError('mixed domain flag must be boolean')
    if event_engine is not None and (type(event_engine) is not str or event_engine not in ('python','rust')):
        raise ValueError('unknown event engine')
    if backend is not None:
        if type(backend) is not str or backend not in ('python','rust-hybrid','rust-native'):
            raise ValueError('unknown co-simulation backend')
        if not mixed:
            raise ValueError('co-simulation backend requires a mixed project')
        expected='python' if backend=='python' else 'rust'
        if event_engine is not None and event_engine!=expected:
            raise ValueError('co-simulation backend conflicts with event engine')
        return CosimBackend(backend,expected)
    if mixed and event_engine != 'python':
        return CosimBackend('rust-native','rust')
    engine=resolve_event_engine(event_engine,mixed=mixed)
    return CosimBackend(('python' if engine=='python' else 'rust-hybrid') if mixed else 'event-only',engine)
