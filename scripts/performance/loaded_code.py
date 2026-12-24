# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Digest of the Python files of the amsforge package that a process would import."""
import hashlib
from pathlib import Path


def identity(package_dir: Path | None = None) -> dict[str, str]:
    if package_dir is None:
        import amsforge
        package_dir = Path(amsforge.__file__).parent
    package_dir = Path(package_dir)
    digest = hashlib.sha256()
    for path in sorted(p for p in package_dir.rglob('*.py') if p.is_file() and '__pycache__' not in p.parts):
        digest.update(path.relative_to(package_dir).as_posix().encode()+b'\0')
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return dict(package_path=str(package_dir), sha256=digest.hexdigest())
