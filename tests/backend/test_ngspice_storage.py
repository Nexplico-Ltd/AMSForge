# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Validate installed bounded-storage evidence against the frozen build identity."""
import hashlib
import importlib
import json
from pathlib import Path

import pytest
from amsforge.backends.ngspice.shared import NgspiceLibraryError

ROOT = Path(__file__).resolve().parents[2]


def storage_metadata(library):
    lock = json.loads((ROOT / 'docker/ngspice/source.json').read_text())
    result = {key: lock[key] for key in ('schema_version', 'capability', 'upstream_revision',
        'source_archive_sha256', 'patch_sha256', 'configure_args')}
    result['library_sha256'] = hashlib.sha256(library.read_bytes()).hexdigest()
    return result


def _verify(path):
    name = 'amsforge.backends.ngspice.storage'
    assert importlib.util.find_spec(name) is not None, 'storage verifier is missing'
    return importlib.import_module(name).verify_storage_capability(path)


@pytest.fixture
def installed(tmp_path):
    library = tmp_path / 'libngspice.so.0'
    library.write_bytes(b'fixture native library')
    manifest = Path(str(library) + '.storage.json')
    metadata = storage_metadata(library)
    manifest.write_text(json.dumps(metadata))
    return library, manifest, metadata


def test_valid_storage_identity_records_manifest_digest(installed):
    library, manifest, metadata = installed
    result = _verify(library)
    assert result == {**metadata, 'manifest_sha256': hashlib.sha256(manifest.read_bytes()).hexdigest()}


def test_library_symlink_uses_resolved_binary_manifest(installed, tmp_path):
    library, manifest, metadata = installed
    link = tmp_path / 'alias.so'; link.symlink_to(library)
    Path(str(link) + '.storage.json').write_text('{}')
    assert _verify(link)['library_sha256'] == metadata['library_sha256']
    assert _verify(link)['manifest_sha256'] == hashlib.sha256(manifest.read_bytes()).hexdigest()


@pytest.mark.parametrize('mutation', (
    {'schema_version': True}, {'schema_version': 2}, {'capability': 'analysis-scoped-save-none-v1'},
    {'capability': 'circuit-scoped-save-none-v1'}, {'upstream_revision': '0'*40},
    {'source_archive_sha256': '0'*64}, {'patch_sha256': '0'*64},
    {'library_sha256': '0'*64}, {'library_sha256': None},
    {'configure_args': []}, {'configure_args': '--with-ngshared'}, {'unexpected': True},
))
def test_invalid_identity_is_rejected(installed, mutation):
    library, manifest, metadata = installed
    metadata.update(mutation)
    manifest.write_text(json.dumps(metadata))
    with pytest.raises(NgspiceLibraryError): _verify(library)


@pytest.mark.parametrize('raw', ('{', '[]', 'null', '{"schema_version":1,"schema_version":1}',
    '\u00ff', '{}'))
def test_malformed_manifest_is_rejected(installed, raw):
    library, manifest, _ = installed
    manifest.write_text(raw)
    with pytest.raises(NgspiceLibraryError): _verify(library)


def test_missing_manifest_is_rejected(installed):
    library, manifest, _ = installed
    manifest.unlink()
    with pytest.raises(NgspiceLibraryError): _verify(library)


def test_changed_library_is_rejected(installed):
    library, _, _ = installed
    library.write_bytes(b'changed binary')
    with pytest.raises(NgspiceLibraryError): _verify(library)


def test_missing_library_is_rejected(tmp_path):
    with pytest.raises(NgspiceLibraryError): _verify(tmp_path / 'missing.so')


def test_binary_hashing_uses_bounded_reads(installed, monkeypatch):
    library, _, metadata = installed
    original = Path.open
    reads = []
    class Reader:
        def __init__(self, stream): self.stream = stream
        def __enter__(self): return self
        def __exit__(self, *args): self.stream.close()
        def read(self, size=-1):
            assert 0 < size <= 1024*1024, 'binary hashing requested an unbounded read'
            reads.append(size)
            return self.stream.read(size)
    def open_file(path, *args, **kwargs):
        stream = original(path, *args, **kwargs)
        return Reader(stream) if path == library and args == ('rb',) else stream
    monkeypatch.setattr(Path, 'open', open_file)
    assert _verify(library)['library_sha256'] == metadata['library_sha256']
    assert reads


def test_library_symlink_cycle_fails_as_capability_error(tmp_path):
    first = tmp_path / 'first.so'; second = tmp_path / 'second.so'
    first.symlink_to(second); second.symlink_to(first)
    with pytest.raises(NgspiceLibraryError): _verify(first)
