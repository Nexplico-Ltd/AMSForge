# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Atomic no-replace publication of verification directories and report files."""
import os
from pathlib import Path
import shutil
import tempfile

from amsforge.backends.ngspice.publish import _publish_new_directory
from .jsonio import canonical_json
from .result import validate_verification


def _new_destination(destination):
    if not destination.parent.is_dir():
        raise FileNotFoundError(f'output parent does not exist: {destination.parent}')
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(f'output destination already exists: {destination}')


def publish_verification(destination: Path, result: dict) -> None:
    destination=Path(destination);_new_destination(destination)
    content=canonical_json(validate_verification(result))
    stage=Path(tempfile.mkdtemp(prefix=f'.{destination.name}.amsforge-',dir=destination.parent))
    try:
        (stage/'verification.json').write_bytes(content)
        _publish_new_directory(stage,destination)
    finally:
        if stage.exists():shutil.rmtree(stage)


def publish_report(destination: Path, rendered: str) -> None:
    destination=Path(destination);_new_destination(destination);temporary=None
    try:
        with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',newline='\n',prefix=f'.{destination.name}.amsforge-',
                                         dir=destination.parent,delete=False) as stream:
            temporary=Path(stream.name)
            stream.write(rendered);stream.flush();os.fsync(stream.fileno())
        os.link(temporary,destination)
    finally:
        if temporary is not None:temporary.unlink(missing_ok=True)
