# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Hash the actual copied source tree, without ownership or timestamp noise."""

import hashlib
import os
from pathlib import Path
import stat
import sys


def context_digest(root: Path) -> str:
    digest = hashlib.sha256(b"amsforge-context-v1\0")
    for path in sorted(root.rglob("*")):
        metadata = path.lstat()
        mode = stat.S_IMODE(metadata.st_mode)
        if path.is_symlink():
            kind, payload = b"link", os.fsencode(os.readlink(path))
        elif path.is_file():
            kind, payload = b"file", path.read_bytes()
        elif path.is_dir():
            kind, payload = b"directory", b""
        else:
            raise ValueError(f"Unsupported context entry: {path}")
        for part in (os.fsencode(path.relative_to(root)), kind, str(mode).encode(), payload):
            digest.update(len(part).to_bytes(8, "big"))
            digest.update(part)
    return "sha256:" + digest.hexdigest()


if __name__ == "__main__":
    print(context_digest(Path(sys.argv[1])))
