# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Resolve the root of the pinned toolchain (container prefix or nix output)."""
from __future__ import annotations

import os
from pathlib import Path

DEFAULT_TOOL_ROOT = Path('/opt/amsforge/tools')


class ToolRootError(ValueError):
    """AMSFORGE_TOOLS names a directory that does not exist."""


def tool_root() -> Path:
    configured = os.environ.get('AMSFORGE_TOOLS')
    if not configured:
        return DEFAULT_TOOL_ROOT
    root = Path(configured)
    if not root.is_dir():
        raise ToolRootError(f'AMSFORGE_TOOLS is not an existing directory: {root}')
    return root


def ngspice_storage_library() -> Path:
    return tool_root() / 'ngspice-storage' / 'lib' / 'libngspice.so'
