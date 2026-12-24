# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Resolve domain defaults without checking availability or falling back."""


def resolve_event_engine(requested: str | None, *, mixed: bool) -> str:
    if requested not in (None, 'python', 'rust'):
        raise ValueError('unknown event engine')
    engine = requested if requested is not None else ('python' if mixed else 'rust')
    return engine
