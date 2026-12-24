# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Bounded snapshots and saved provenance, with no live source dependencies."""
import errno
import hashlib
import math
import os
from pathlib import Path
import shutil
import stat
import tempfile
from amsforge.probes.recording.reader import RecordingReader, file_digest
from amsforge.probes.recording.policy import strict_document
from amsforge.probes.recording.model import RecordingError
from .model import ArtifactRef, InspectionError

REQUIRED = ('probe-recording.json', 'probe-observations.ndjson.gz')
OPTIONAL = ('assignments.ndjson', 'synchronization.ndjson', 'model.ir.json', 'origin-map.json', 'manifest.json')
NAMES = REQUIRED + OPTIONAL


def identity(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def regular(path):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError as exc:
        if exc.errno in (errno.ELOOP, errno.ENXIO):
            raise InspectionError('INSPECTION_INPUT', 'Artifact must be a regular file.', artifact=path.name) from exc
        raise
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        raise InspectionError('INSPECTION_INPUT', 'Artifact must be a regular file.', artifact=path.name)
    return os.fdopen(fd, 'rb')


def parse(content, name, index=None):
    try:
        value = strict_document(content, format='json', source_path=name)
        if type(value) is not dict:
            raise ValueError('Artifact record must be an object.')
        if 'schema_version' in value and value['schema_version'] not in ('1.0', '1.1', '1.2', '1.3', '1.4', '1.5', '1.6', '1.7', '1.8', '1.9', '1.10', '1.11', '1.12'):
            raise InspectionError('INSPECTION_VERSION', 'Unsupported artifact version.', artifact=name, record_index=index)
        if name=='manifest.json' and 'event_engine' in value:
            from amsforge.runtime.rust_core.provenance import validate_engine_block
            validate_engine_block(value['event_engine'])
        def finite(v):
            if type(v) is float and not math.isfinite(v):
                raise ValueError('Nonfinite JSON value.')
            if type(v) is dict:
                for item in v.values():finite(item)
            elif type(v) is list:
                for item in v:finite(item)
        finite(value)
        return value
    except (RecordingError, ValueError, RecursionError) as exc:
        if isinstance(exc, InspectionError):raise
        raise InspectionError('INSPECTION_INPUT', str(exc), artifact=name, record_index=index) from exc


class InspectionInputs:
    def __init__(self, run):
        self.run = Path(run)
        self._temporary = None

    def __enter__(self):
        self._temporary = tempfile.TemporaryDirectory(prefix='amsforge-inspection-')
        self.root = Path(self._temporary.name)
        try:
            self._identities = {}
            hashes = {}
            for name in NAMES:
                path = self.run / name
                try:
                    info = path.lstat()
                except FileNotFoundError:
                    if name in REQUIRED:
                        raise InspectionError('INSPECTION_INPUT', 'Completed probe recording is required.', artifact=name)
                    continue
                if not stat.S_ISREG(info.st_mode):
                    raise InspectionError('INSPECTION_INPUT', 'Artifact must be a regular file.', artifact=name)
                with regular(path) as source, (self.root / name).open('wb') as destination:
                    before = identity(os.fstat(source.fileno()))
                    if before != identity(info):
                        self._changed(name)
                    shutil.copyfileobj(source, destination, length=1024*1024)
                    if identity(os.fstat(source.fileno())) != before:
                        self._changed(name)
                self._identities[name] = before
                hashes[name] = file_digest(self.root / name)
            self.digests = tuple(sorted(hashes.items()))
            self.availability = tuple((n, 'available' if n in hashes else 'unavailable') for n in NAMES)
            self.metadata = RecordingReader(self.root).metadata
            self.bindings = tuple((n, 'unavailable') for n in sorted(hashes))
            for name in OPTIONAL:
                if name not in hashes:continue
                if name.endswith('.ndjson'):
                    for _ in self.iter_json_rows(name):pass
                else:self.read_json(name)
            self._validate_bindings(hashes)
            self.recheck()
            return self
        except BaseException:
            self._temporary.cleanup()
            raise

    def __exit__(self, *exc):
        self._temporary.cleanup()

    def _changed(self, name):
        raise InspectionError('INSPECTION_INTEGRITY', 'Artifact changed during inspection.', artifact=name)

    def recheck(self):
        hashes = dict(self.digests)
        for name in NAMES:
            try:info = (self.run / name).lstat()
            except FileNotFoundError:info = None
            if name not in hashes:
                if info is not None:self._changed(name)
                continue
            if info is None or not stat.S_ISREG(info.st_mode) or identity(info) != self._identities[name]:
                self._changed(name)
            with regular(self.run / name) as source:
                digest = hashlib.file_digest(source, 'sha256').hexdigest()
                if identity(os.fstat(source.fileno())) != self._identities[name] or digest != hashes[name]:
                    self._changed(name)

    def read_json(self, name):
        if name not in OPTIONAL or not name.endswith('.json'):
            raise InspectionError('INSPECTION_INPUT', 'Unexpected metadata artifact.', artifact=name)
        with (self.root / name).open('rb') as source:
            content = source.read(16*1024*1024+1)
        if len(content) > 16*1024*1024:
            raise InspectionError('INSPECTION_INPUT', 'Metadata exceeds 16 MiB.', artifact=name)
        return parse(content, name)

    def iter_json_rows(self, name):
        if name not in ('assignments.ndjson', 'synchronization.ndjson'):
            raise InspectionError('INSPECTION_INPUT', 'Unexpected trace artifact.', artifact=name)
        digest = dict(self.digests)[name]
        with (self.root / name).open('rb') as source:
            index = 0
            while line := source.readline(1024*1024+1):
                if len(line) > 1024*1024 or not line.endswith(b'\n'):
                    raise InspectionError('INSPECTION_INPUT', 'Oversized or incomplete trace row.', artifact=name, record_index=index)
                yield ArtifactRef(name, digest, index, index+1), parse(line, name, index)
                index += 1

    def _validate_bindings(self, hashes):
        if 'manifest.json' not in hashes:return
        manifest = self.read_json('manifest.json')
        block = manifest.get('probe_recording')
        if type(block) is not dict or block.get('schema_version') != '1.0':
            raise InspectionError('INSPECTION_INPUT', 'Manifest lacks valid recording bindings.', artifact='manifest.json')
        bound = block.get('artifacts')
        if type(bound) is not dict or set(bound) != set(REQUIRED):
            raise InspectionError('INSPECTION_INPUT', 'Invalid recording artifact bindings.', artifact='manifest.json')
        bindings = dict(self.bindings)
        for name, digest in bound.items():
            if hashes.get(name) != digest:
                raise InspectionError('INSPECTION_INTEGRITY', 'Manifest artifact digest mismatch.', artifact=name)
            bindings[name] = 'recording_bound'
        # Source-cross bundles can bind supplemental artifacts; other historic runs may not.
        extra = manifest.get('source_cross_artifacts', {})
        if type(extra) is not dict:
            raise InspectionError('INSPECTION_INPUT', 'Invalid supplemental artifact bindings.', artifact='manifest.json')
        for name in OPTIONAL:
            if name in extra and name in hashes:
                if extra[name] != hashes[name]:
                    raise InspectionError('INSPECTION_INTEGRITY', 'Supplemental digest mismatch.', artifact=name)
                bindings[name] = 'recording_bound'
        self.bindings = tuple(sorted(bindings.items()))
