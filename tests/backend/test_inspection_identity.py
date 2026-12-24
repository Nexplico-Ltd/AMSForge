# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
import hashlib
import json
from pathlib import Path
import pytest
from amsforge.backends.ngspice.inspection_evidence import load_inspection_policy
from amsforge.backends.ngspice.inspection_identity import inspect_identity
from amsforge.backends.ngspice.storage import _BUILD_IDENTITY
from amsforge.backends.ngspice.discontinuity import _IDENTITY as DISC
from amsforge.backends.ngspice.crossing import _IDENTITY as CROSS
from amsforge.backends.ngspice.source_cross import _SOURCE_IDENTITY, _QUALIFICATION_SHA256


def make_installation(root):
    prefix = root/'tools/ngspice-storage'
    library = prefix/'lib/libngspice.so.0'
    library.parent.mkdir(parents=True)
    library.write_bytes(b'fake ELF')
    digest = hashlib.sha256(library.read_bytes()).hexdigest()
    for role, identity in [('storage', _BUILD_IDENTITY), ('discontinuity', DISC), ('crossing', CROSS), ('source-cross', _SOURCE_IDENTITY)]:
        value = dict(identity, library_sha256=digest)
        if role == 'source-cross': value['physical_probes'] = dict(smooth='a'*64,zero_plateau='b'*64,capacity='c'*64,qualification_sha256=_QUALIFICATION_SHA256)
        Path(str(library)+'.'+role+'.json').write_text(json.dumps(value))
    alias = library.with_name('libngspice.so'); alias.symlink_to(library.name)
    header = prefix/'include/ngspice/sharedspice.h'; header.parent.mkdir(parents=True); header.write_text('fixture header')
    models = prefix/'lib/ngspice'; models.mkdir()
    for name in load_inspection_policy()['models']: (models/name).write_bytes(name.encode())
    compiler=root/'tools/openvaf/bin/openvaf'; compiler.parent.mkdir(parents=True); compiler.write_bytes(b'compiler')
    (root/'toolchain').mkdir()
    (root/'toolchain/ngspice-source.json').write_text(json.dumps(load_inspection_policy()['build']))
    build = load_inspection_policy()['build']
    (root/'toolchain.lock.json').write_text(json.dumps(dict(ngspice=dict(commit=build['upstream_revision'],archive_sha256=build['source_archive_sha256']))))
    files = {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in root.rglob('*') if p.is_file()}
    (root/'toolchain-record.json').write_text(json.dumps(dict(schema_version=1, lock_sha256=hashlib.sha256((root/'toolchain.lock.json').read_bytes()).hexdigest(),files=files)))
    return alias


def test_missing_selected_library_returns_failed_snapshot(tmp_path):
    snapshot = inspect_identity(tmp_path/'missing')
    assert snapshot.checks[0].status == 'unavailable'
    assert snapshot.identity['library'] is None


def test_passive_identity_accepts_symlink_and_spaces(tmp_path):
    library = make_installation(tmp_path/'space root')
    result = inspect_identity(library)
    assert all(c.status == 'pass' for c in result.checks)
    assert result.identity['library']['path'] == str(library.resolve())
    assert len(result.identity['models']) == 6


@pytest.mark.parametrize('relative', ['include/ngspice/sharedspice.h','lib/ngspice/digital.cm','lib/libngspice.so.0.storage.json','lib/libngspice.so.0.discontinuity.json','lib/libngspice.so.0.crossing.json','lib/libngspice.so.0.source-cross.json'])
@pytest.mark.parametrize('mode',['missing','changed'])
def test_invalid_installed_file_fails(tmp_path, relative, mode):
    library = make_installation(tmp_path/'root')
    file = library.parent.parent/relative
    if mode == 'missing': file.unlink()
    else: file.write_bytes(b'changed')
    assert any(c.required and c.status != 'pass' for c in inspect_identity(library).checks)


@pytest.mark.parametrize('name', ['toolchain.lock.json','toolchain-record.json'])
def test_missing_build_record_fails(tmp_path, name):
    library = make_installation(tmp_path/'root'); (tmp_path/'root'/name).unlink()
    assert any(c.required and c.status != 'pass' for c in inspect_identity(library).checks)


def test_self_consistent_unsupported_source_rejected(tmp_path):
    library = make_installation(tmp_path/'root')
    path = tmp_path/'root/toolchain/ngspice-source.json'
    value = json.loads(path.read_bytes()); value['upstream_revision'] = '0'*40; path.write_text(json.dumps(value))
    assert next(c for c in inspect_identity(library).checks if c.id == 'build').status == 'fail'


def test_extra_model_is_not_accepted(tmp_path):
    library = make_installation(tmp_path/'root')
    (library.parent/'ngspice/extra.cm').write_bytes(b'extra')
    assert next(c for c in inspect_identity(library).checks if c.id == 'models').status == 'fail'


def test_composition_inputs_are_bound_before_native_loading(tmp_path):
    library=make_installation(tmp_path/'root')
    result=inspect_identity(library)
    assert next(c for c in result.checks if c.id=='composition-inputs').status=='pass'
    assert any('openvaf' in row['path'] for row in result.identity['composition'])
    (tmp_path/'root/tools/openvaf/bin/openvaf').write_bytes(b'changed compiler')
    assert next(c for c in inspect_identity(library).checks if c.id=='composition-inputs').status=='fail'
