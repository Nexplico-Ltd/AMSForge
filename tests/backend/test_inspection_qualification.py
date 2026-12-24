# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
import importlib.util
from pathlib import Path
import pytest
from tests.integration.backend_inspection_containers import selected_image, validate_installed_package

ROOT=Path(__file__).resolve().parents[2]


def audit_module():
    spec=importlib.util.spec_from_file_location('m81_qualification',ROOT/'scripts/qualify-m81-inspection.py')
    module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


def test_required_image_selection_cannot_skip(monkeypatch):
    monkeypatch.setenv('AMSFORGE_REQUIRE_INSPECTION','1')
    monkeypatch.delenv('AMSFORGE_INSPECTION_DOCKER_IMAGE',raising=False)
    with pytest.raises(pytest.fail.Exception): selected_image('docker')


@pytest.mark.parametrize('path',['/workspace/src/amsforge/__init__.py','/other/package/amsforge/__init__.py'])
def test_installed_package_rejects_checkout_shadowing(path):
    with pytest.raises(ValueError): validate_installed_package(dict(path=path,sha256='a'*64,policy=True,fixture=True))


def test_installed_package_requires_packaged_data():
    with pytest.raises(ValueError): validate_installed_package(dict(path='/tmp/m81-installed/amsforge/__init__.py',sha256='a'*64,policy=True,fixture=False))


def test_acceptance_rejects_tampered_evidence(tmp_path):
    audit=audit_module()
    (tmp_path/'file.log').write_text('original')
    index=dict(schema_version='1.0',source_revision='a'*40,wheel_sha256='b'*64,images=dict(docker='sha256:'+'c'*64,podman='sha256:'+'d'*64),evidence={'file.log':'0'*64})
    from amsforge.backends.ngspice.inspection_evidence import canonical
    (tmp_path/'acceptance.json').write_bytes(canonical(index))
    with pytest.raises(ValueError,match='digest'): audit.verify_acceptance(tmp_path)


def test_podman_bare_image_digest_is_normalized(monkeypatch):
    import tests.integration.backend_inspection_containers as module
    from types import SimpleNamespace
    image='sha256:'+'a'*64
    monkeypatch.setenv('AMSFORGE_INSPECTION_PODMAN_IMAGE',image)
    monkeypatch.setattr(module.shutil,'which',lambda _: '/bin/podman')
    monkeypatch.setattr(module.subprocess,'run',lambda *a,**k:SimpleNamespace(returncode=0,stdout='a'*64+'\n'))
    assert module.selected_image('podman')==image
