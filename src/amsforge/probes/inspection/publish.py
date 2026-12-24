# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Spool fully checked inspection output before delivering successful bytes."""
import os
from pathlib import Path
import shutil
import tempfile
from .service import prepare_inspection
from .render import write_inspection


def publish_inspection(run, query, *, format, output, stdout):
    output = Path(output) if output is not None else None
    if output is not None:
        if output.exists() or output.is_symlink():raise FileExistsError('Inspection destination must be new.')
        if not output.parent.is_dir():raise FileNotFoundError('Inspection output parent must exist.')
    with prepare_inspection(run, query) as prepared:
        spool = prepared.inputs.root / 'output.spool'
        with spool.open('w', encoding='utf-8', newline='\n') as stream:
            write_inspection(prepared, stream, format=format)
            stream.flush()
            os.fsync(stream.fileno())
        prepared.recheck()
        if output is None:
            with spool.open('r', encoding='utf-8') as source:
                shutil.copyfileobj(source, stdout, length=65536)
            stdout.flush()
        else:
            fd, name = tempfile.mkstemp(prefix=f'.{output.name}.amsforge-inspection-', dir=output.parent)
            try:
                with os.fdopen(fd, 'wb') as destination, spool.open('rb') as source:
                    shutil.copyfileobj(source, destination, length=1024*1024)
                    destination.flush()
                    os.fsync(destination.fileno())
                prepared.recheck()
                os.link(name, output, follow_symlinks=False)
            finally:os.unlink(name)
