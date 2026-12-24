# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Strict JSON and durable, exclusive evidence publication."""
import hashlib
import json
import math
import os
from pathlib import Path, PurePosixPath
import shutil
import tempfile


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode('utf-8')


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def file_digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def _pairs(items):
    result={}
    for key, value in items:
        if key in result:
            raise ValueError('duplicate JSON key: '+key)
        result[key]=value
    return result


def _finite(value):
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError('nonfinite JSON number')
    if isinstance(value, dict):
        for item in value.values(): _finite(item)
    elif isinstance(value, list):
        for item in value: _finite(item)


def read_json(path: Path) -> dict:
    value=json.loads(Path(path).read_bytes(), object_pairs_hook=_pairs,
                     parse_constant=lambda x: (_ for _ in ()).throw(ValueError('nonfinite JSON number: '+x)))
    _finite(value)
    if type(value) is not dict:
        raise ValueError('expected JSON object')
    return value


def sync_directory(path):
    fd=os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try: os.fsync(fd)
    finally: os.close(fd)


def write_new(path: Path, record: dict) -> None:
    path=Path(path)
    content=canonical(record)+b'\n'
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name=tempfile.mkstemp(prefix='.'+path.name+'-', dir=path.parent)
    private=Path(name)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(content); stream.flush(); os.fsync(stream.fileno())
        # link(2) is atomic and refuses an existing destination; private is owned.
        os.link(private, path)
        sync_directory(path.parent)
    finally:
        private.unlink()


def inventory(root: Path) -> dict[str,str]:
    root=Path(root)
    if root.is_symlink() or not root.is_dir():
        raise ValueError('inventory root must be a real directory')
    result={}
    for directory, dirs, files in os.walk(root, followlinks=False):
        for name in dirs+files:
            path=Path(directory)/name
            if path.is_symlink() or not (path.is_dir() or path.is_file()):
                raise ValueError('redirected or special inventory member: '+str(path))
            if path.is_file():
                result[path.relative_to(root).as_posix()]=file_digest(path)
    return dict(sorted(result.items()))


def verify_inventory(root: Path, expected: dict) -> None:
    if type(expected) is not dict:
        raise ValueError('invalid inventory')
    for name, sha in expected.items():
        p=PurePosixPath(name)
        if p.is_absolute() or '..' in p.parts or p.as_posix()!=name or not p.parts or not valid_sha(sha):
            raise ValueError('invalid inventory member')
    if inventory(root)!=expected:
        raise ValueError('inventory changed: '+str(root))


def valid_sha(value):
    return type(value) is str and len(value)==64 and all(c in '0123456789abcdef' for c in value)


def copy_view(source: Path, destination: Path) -> dict:
    source, destination=Path(source).absolute(), Path(destination).absolute()
    if source==destination or source in destination.parents or destination in source.parents:
        raise ValueError('verification view must be separate')
    before=inventory(source)
    shutil.copytree(source, destination, copy_function=shutil.copyfile)
    verify_inventory(source, before)
    verify_inventory(destination, before)
    return before
