# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Build identity, isolated optional distributions and base package boundaries."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import zipfile
import pytest


def test_build_output_preserves_existing_directory(tmp_path):
    from scripts.release.build_rust_runtime import main
    output=tmp_path/'output';output.mkdir();(output/'keep').write_text('preserve')
    assert main(['--output-dir',str(output)])==2
    assert (output/'keep').read_text()=='preserve'


def test_compiler_identity_requires_the_declared_pin(tmp_path):
    from scripts.release.build_rust_runtime import build_identity
    (tmp_path/'rust-toolchain.toml').write_text('[toolchain]\nchannel="0.0.0"\n')
    (tmp_path/'Cargo.lock').write_text('locked')
    (tmp_path/'build-requirements.lock').write_text('maturin==1.8.3\n')
    with pytest.raises(ValueError,match='compiler'):build_identity(tmp_path)


def test_source_identity_changes_with_locked_inputs(tmp_path):
    from scripts.release.build_rust_runtime import source_digest
    (tmp_path/'Cargo.lock').write_text('one')
    (tmp_path/'src').mkdir();(tmp_path/'src/lib.rs').write_text('source')
    original=source_digest(tmp_path)
    (tmp_path/'target').mkdir();(tmp_path/'target/generated').write_text('ignore')
    assert source_digest(tmp_path)==original
    (tmp_path/'Cargo.lock').write_text('two')
    assert source_digest(tmp_path)!=original


def test_optional_wheel_rejects_root_pollution(tmp_path):
    from scripts.release.build_rust_runtime import inspect_optional
    wheel=tmp_path/'bad.whl'
    with zipfile.ZipFile(wheel,'w') as archive:
        archive.writestr('Cargo.lock','unexpected site-packages root file')
    with pytest.raises(ValueError,match='wheel'):inspect_optional(wheel,tmp_path/'absent.tar.gz')


def test_installed_optional_distribution_packages(tmp_path):
    location=os.environ.get('AMSFORGE_RUST_PACKAGE_DIR')
    if not location:
        if os.environ.get('AMSFORGE_REQUIRE_RUST_PACKAGES')=='1':pytest.fail('Required optional package evidence missing.')
        pytest.skip('Optional package qualification not requested.')
    from scripts.release.build_rust_runtime import inspect_optional
    directory=Path(location)
    report=inspect_optional(next(directory.glob('*.whl')),next(directory.glob('*.tar.gz')))
    assert report['version']=='1.0.0'
    assert report['wheel_sha256'] and report['sdist_sha256']
    assert 'Cargo.lock' in report['sdist_members']
    assert 'src/lib.rs' in report['sdist_members']
    assert 'src/timing.rs' in report['sdist_members']
    assert 'src/python_bindings.rs' in report['sdist_members']
    assert 'src/physical_program.rs' in report['sdist_members']
    assert 'LICENSE' in report['sdist_members'] and 'NOTICE' in report['sdist_members']


def test_protocol4_optional_sdist_rebuild(tmp_path):
    maturin=pytest.importorskip('maturin')
    import shutil
    import tarfile
    root=Path(__file__).resolve().parents[2]
    def build(manifest,out):
        out.mkdir()
        return subprocess.run([sys.executable,'-m','maturin','sdist','--manifest-path',str(manifest),'--out',str(out)],cwd=manifest.parent,capture_output=True,text=True,env={**os.environ,'CARGO_NET_OFFLINE':'true'})
    first=build(root/'native'/'event-runtime'/'Cargo.toml',tmp_path/'first')
    assert first.returncode==0,first.stderr
    archive=next((tmp_path/'first').glob('*.tar.gz'))
    with tarfile.open(archive,'r:gz') as handle:handle.extractall(tmp_path/'extracted',filter='data')
    extracted=next((tmp_path/'extracted').iterdir())
    assert (extracted/'PKG-INFO').exists()
    second=build(extracted/'Cargo.toml',tmp_path/'second')
    assert second.returncode==0,second.stdout+second.stderr
    third=build(extracted/'Cargo.toml',tmp_path/'third')
    assert third.returncode==0,third.stdout+third.stderr
    assert next((tmp_path/'second').glob('*.tar.gz')).read_bytes()==next((tmp_path/'third').glob('*.tar.gz')).read_bytes()
    assert (extracted/'src/timing.rs').is_file()


def test_optional_wheel_rebuilds_twice_from_same_sdist(tmp_path,monkeypatch):
    location=os.environ.get('AMSFORGE_RUST_PACKAGE_DIR')
    if not location:
        if os.environ.get('AMSFORGE_REQUIRE_RUST_PACKAGES')=='1':pytest.fail('Required optional package evidence missing.')
        pytest.skip('Optional package rebuild qualification not requested.')
    pytest.importorskip('maturin')
    import tarfile
    from scripts.release.build_rust_runtime import build_optional
    with tarfile.open(next(Path(location).glob('*.tar.gz')),'r:gz') as archive:
        archive.extractall(tmp_path/'extracted',filter='data')
    source=next((tmp_path/'extracted').iterdir())
    monkeypatch.setenv('CARGO_NET_OFFLINE','true')
    outputs=[]
    for n in range(2):
        monkeypatch.setenv('CARGO_TARGET_DIR',str(tmp_path/f'target-{n}'))
        output=tmp_path/f'rebuilt-{n}'
        report=build_optional(source,output)
        assert report['qualification_compiler'] is True
        outputs.append(output)
    for suffix in ('*.whl','*.tar.gz'):
        assert next(outputs[0].glob(suffix)).read_bytes()==next(outputs[1].glob(suffix)).read_bytes()
    isolated=tmp_path/'installed'
    result=subprocess.run([sys.executable,'-m','venv',str(isolated)],capture_output=True,text=True)
    assert result.returncode==0,result.stderr
    interpreter=isolated/'bin/python'
    result=subprocess.run([str(interpreter),'-m','pip','install','--no-index','--no-deps',str(next(outputs[0].glob('*.whl')))],capture_output=True,text=True)
    assert result.returncode==0,result.stdout+result.stderr
    script='import json,amsforge_rust_runtime as r;assert r.PROTOCOL_VERSION==4;assert r.Core(json.dumps(dict(protocol=4,schema="1.2",name="empty",spans=1,declarations=[],expressions=[],blocks=[],processes=[])).encode()).next_time() is None'
    result=subprocess.run([str(interpreter),'-I','-c',script],capture_output=True,text=True)
    assert result.returncode==0,result.stdout+result.stderr


def test_optional_binding_api_remains_compatible():
    runtime=pytest.importorskip('amsforge_rust_runtime')
    assert runtime.PROTOCOL_VERSION==4
    data=dict(protocol=4,schema='1.2',name='empty',spans=1,
              declarations=[],expressions=[],blocks=[],processes=[])
    core=runtime.Core(json.dumps(data).encode())
    assert core.next_time() is None
    data['schema']='1.7'
    data['physical']=dict(period=['1','3'],horizon=['2','3'],tolerance=['0','1'],
                          limit='64',external_symbols=[])
    physical=runtime.PhysicalCore(json.dumps(data).encode())
    assert physical.next_time() is None
    batch=physical.drain_at(['0','1'])
    assert isinstance(batch,runtime.NativeBatch)
    assert type(batch.payload) is bytes and batch.status=='empty'
    assert batch.completed_dispatches==0
    with pytest.raises(AttributeError):batch.status='changed'
    assert runtime._render_float(-0.0)=='-0.0'
    assert runtime._render_natural(2**128)=='340282366920938463463374607431768211456'
