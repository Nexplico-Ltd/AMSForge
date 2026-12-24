# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Saved native worker identity is strict and independent of live Rust bindings."""
import builtins
import pytest
from amsforge.runtime.rust_core.provenance import validate_engine_block


def native_identity():
    return dict(schema_version='2.0', engine='rust', implementation='native-worker',
                distribution_version='0.4.0', worker_sha256='a'*64, core_source_sha256='b'*64)


def test_native_identity_needs_no_python_extension(monkeypatch):
    original = builtins.__import__
    def checked(name, *args, **kwargs):
        if name.startswith('amsforge_rust_runtime'):
            raise AssertionError('offline native evidence imported PyO3')
        return original(name, *args, **kwargs)
    monkeypatch.setattr(builtins, '__import__', checked)
    value = native_identity()
    assert validate_engine_block(value) == value


@pytest.mark.parametrize('field,value', [('worker_sha256','bad'), ('core_source_sha256',None),
    ('implementation','pyo3'), ('extension_sha256','c'*64), ('protocol_version',4), ('schema_version','1.0')])
def test_native_identity_rejects_cross_schema_substitution(field, value):
    block = native_identity()
    block[field] = value
    with pytest.raises(ValueError):
        validate_engine_block(block)


@pytest.mark.parametrize('damage', [None, 'discontinuity', 'crossing', 'source_cross', 'unknown'])
def test_linked_capabilities_bind_one_actual_library(tmp_path, damage):
    from dataclasses import replace
    from tests.backend.test_project_job_publish import fixture, refresh_inventory
    from tests.runtime.rust_core.test_native_worker import executable
    from amsforge.runtime.rust_core.native_worker import snapshot
    from amsforge.project_job_publish import validate_worker_result
    from amsforge.backends.ngspice.discontinuity import _IDENTITY
    import hashlib
    import json
    job, outcome, result, record = fixture(tmp_path)
    tools = tmp_path / 'tools'
    tools.mkdir()
    path, _ = executable(tools)
    selected = snapshot(path)
    manifest = json.loads((result / 'manifest.json').read_bytes())
    capability = dict(_IDENTITY, library_sha256='a'*64, manifest_sha256='b'*64)
    manifest.update(event_engine=selected.engine, ngspice_shared_library='/lib/libngspice.so',
                    ngspice_discontinuity_capability=capability)
    linked = dict(storage=manifest['ngspice_storage_capability'], discontinuity=capability.copy())
    if damage is not None:
        linked[damage] = dict(capability, library_sha256='0'*64)
    build = dict(selected.build, linked_ngspice=dict(library_path='/lib/libngspice.so', library_sha256='a'*64,
                                                    capabilities=linked),
                 linked_zlib=dict(version='1.2.13',library_path='/lib/libz.so.1',library_sha256='c'*64))
    content = json.dumps(build).encode()
    (result / 'native-build-identity.json').write_bytes(content)
    manifest['cosim_backend'] = dict(schema_version='1.0',kind='rust-native',prepared_bundle_sha256='d'*64,
                                    build_identity_sha256=hashlib.sha256(content).hexdigest())
    (result / 'manifest.json').write_text(json.dumps(manifest))
    refresh_inventory(result, record)
    def validate():
        return validate_worker_result(replace(job,event_engine='rust'),outcome,result,record,
                                      native_identity=selected,prepared_bundle_sha256='d'*64)
    if damage is None:
        assert validate() == manifest
    else:
        with pytest.raises(ValueError): validate()
