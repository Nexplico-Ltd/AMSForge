# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Safe regular-file reads for spec check inputs."""
from pathlib import Path

from .errors import CheckError

DEFAULT_LIMIT = 268435456


def read_regular_file(root: Path, relative: str, *, limit: int = DEFAULT_LIMIT) -> bytes:
    parts = Path(relative)
    if parts.is_absolute() or ".." in parts.parts or not parts.parts:
        raise CheckError("CHK-IO", f"{relative}: unsafe path")
    path = Path(root)
    for component in parts.parts:
        path = path / component
        if path.is_symlink():
            raise CheckError("CHK-IO", f"{relative}: symlinks are unsupported")
    try:
        if not path.is_file():
            raise CheckError("CHK-IO", f"{relative}: not a regular file")
        if path.stat().st_size > limit:
            raise CheckError("CHK-IO", f"{relative}: larger than {limit} bytes")
        return path.read_bytes()
    except OSError as exc:
        raise CheckError("CHK-IO", f"{relative}: {exc}") from exc
