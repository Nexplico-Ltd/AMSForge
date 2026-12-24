# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
import pytest


def valid():return dict(schema_version='1.0',engine='rust',distribution_version='0.4.0',protocol_version=2,extension_sha256='a'*64)


@pytest.mark.parametrize('field,value',[('schema_version','2.0'),('engine','python'),('protocol_version',True),('protocol_version',1),('extension_sha256','bad'),('distribution_version','')])
def test_saved_engine_block_rejects_invalid_evidence(field,value):
    from amsforge.runtime.rust_core.provenance import validate_engine_block
    block=valid();block[field]=value
    with pytest.raises(ValueError):validate_engine_block(block)


@pytest.mark.rust_native
def test_live_engine_identity_binds_actual_binary():
    import hashlib
    from pathlib import Path
    from amsforge.runtime.rust_core.provenance import runtime_identity,validate_engine_block
    from amsforge.runtime.rust_core.loader import load_runtime
    block=runtime_identity()
    assert validate_engine_block(block)==block
    assert block['extension_sha256']==hashlib.sha256(Path(load_runtime().__file__).read_bytes()).hexdigest()


@pytest.mark.rust_native
def test_runtime_identity_never_loads_the_whole_extension_into_memory(monkeypatch):
    import hashlib
    from pathlib import Path
    from amsforge.runtime.rust_core.loader import load_runtime
    from amsforge.runtime.rust_core.provenance import runtime_identity
    expected=hashlib.file_digest(open(load_runtime().__file__,'rb'),'sha256').hexdigest()
    def forbidden(self):raise AssertionError('read_bytes would hold the whole extension in memory')
    monkeypatch.setattr(Path,'read_bytes',forbidden)
    assert runtime_identity()['extension_sha256']==expected


@pytest.mark.parametrize('protocol', [2, 3, 4])
def test_saved_protocol2_evidence_needs_no_extension(monkeypatch, protocol):
    import builtins
    from amsforge.runtime.rust_core.provenance import validate_engine_block
    original = builtins.__import__
    def checked(name, *args, **kwargs):
        if name.startswith('amsforge_rust_runtime'):
            raise AssertionError('Offline evidence must not import the extension')
        return original(name, *args, **kwargs)
    monkeypatch.setattr(builtins, '__import__', checked)
    block = valid()
    block['protocol_version'] = protocol
    assert validate_engine_block(block) == block
