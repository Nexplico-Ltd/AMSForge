# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""All-or-nothing publication of generated ngspice backend artifacts."""

from __future__ import annotations

import ctypes
import errno
import os
from pathlib import Path
import shutil
import tempfile


_AT_FDCWD = -100
_RENAME_NOREPLACE = 1


def _publish_new_directory(staging: Path, destination: Path) -> None:
    """Atomically move staging to a destination that must not already exist."""
    libc = ctypes.CDLL(None, use_errno=True)
    try:
        renameat2 = libc.renameat2
    except AttributeError as exc:
        raise OSError("atomic no-replace directory publication is unavailable") from exc
    renameat2.argtypes = [
        ctypes.c_int,
        ctypes.c_char_p,
        ctypes.c_int,
        ctypes.c_char_p,
        ctypes.c_uint,
    ]
    renameat2.restype = ctypes.c_int
    result = renameat2(
        _AT_FDCWD,
        os.fsencode(staging),
        _AT_FDCWD,
        os.fsencode(destination),
        _RENAME_NOREPLACE,
    )
    if result != 0:
        error = ctypes.get_errno()
        if error in {errno.ENOSYS, errno.EINVAL, errno.EOPNOTSUPP}:
            raise OSError(error, "atomic no-replace directory publication is unavailable", str(destination))
        raise OSError(error, os.strerror(error), str(destination))


def publish_backend_artifacts(
    destination: Path, veriloga: str, netlist: str
) -> None:
    """Write both UTF-8 artifacts privately, then publish the new directory."""
    parent = destination.parent
    if not parent.is_dir():
        raise OSError(f"output parent directory does not exist: {parent}")
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(
            errno.EEXIST, "output destination already exists", str(destination)
        )

    staging: Path | None = None
    try:
        staging = Path(
            tempfile.mkdtemp(prefix=f".{destination.name}.amsforge-", dir=parent)
        )
        (staging / "model.va").write_text(
            veriloga, encoding="utf-8", newline="\n"
        )
        (staging / "model.cir").write_text(
            netlist, encoding="utf-8", newline="\n"
        )
        _publish_new_directory(staging, destination)
        staging = None
    finally:
        if staging is not None:
            shutil.rmtree(staging)
