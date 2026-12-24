# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Reject toolchain input drift before starting expensive native builds."""
import hashlib
import importlib.util
from functools import lru_cache
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]


@lru_cache(maxsize=1)
def validator():
    assert (ROOT / 'docker/toolchain.py').is_file(), 'toolchain input validator is missing'
    spec = importlib.util.spec_from_file_location('amsforge_native_toolchain', ROOT / 'docker/toolchain.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def valid_lock():
    return {
        'schema_version': 1, 'architecture': 'amd64',
        'base_image': 'docker.io/library/ubuntu:noble-20241015',
        'base_digest': 'sha256:' + 'a' * 64,
        'apt_snapshot': '20250115T000000Z',
        'apt_suites': ['noble', 'noble-updates', 'noble-security'],
        'packages': {'build': {'rustc': '1.75.0+dfsg0ubuntu1-0ubuntu7.1', 'llvm-16-dev': '1:16.0.6-23ubuntu4', 'clang-16': '1:16.0.6-23ubuntu4', 'lld-16': '1:16.0.6-23ubuntu4', 'libpolly-16-dev': '1:16.0.6-23ubuntu4', 'zlib1g-dev': '1:1.3.dfsg-3.1ubuntu2.1'},
                     'runtime': {'python3': '3.12.3-0ubuntu2', 'time': '1.9-0.2build1'}},
        'python_version': '3.12.3', 'build_jobs': 2,
        'ca_bootstrap': {'url': 'https://snapshot.ubuntu.com/ubuntu/20250115T000000Z/pool/main/c/ca-certificates/ca-certificates_20240203_all.deb', 'sha256': 'f' * 64},
        'openvaf': {
            'commit': '2ab0d05fcf9ffd21cc5f49022b7624224cb96b1f', 'version': '23.5.0',
            'source_url': 'https://codeload.github.com/dwarning/OpenVAF/tar.gz/2ab0d05fcf9ffd21cc5f49022b7624224cb96b1f',
            'archive_sha256': 'b' * 64, 'cargo_lock_sha256': 'c' * 64,
            'patch_sha256': 'd' * 64,
            'gvn_patch_sha256': hashlib.sha256(b'gvn equality correction\n').hexdigest(),
            'idt_patch_sha256': hashlib.sha256(b'idt integral correction\n').hexdigest(),
            'notices': ['LICENSE', 'copyright'],
        },
        'ngspice': {
            'commit': '80d22fc802557f8068d83637be905e1536e1c2a4',
            'source_url': 'https://codeload.github.com/imr/ngspice/tar.gz/80d22fc802557f8068d83637be905e1536e1c2a4',
            'archive_sha256': 'e' * 64, 'notices': ['COPYING'],
        },
        'libfst': {
            'commit': '518618135dea24344fb5499132e1d0da2e80dd7a',
            'source_url': 'https://codeload.github.com/gtkwave/libfst/tar.gz/518618135dea24344fb5499132e1d0da2e80dd7a',
            'archive_sha256': 'a'*64, 'notices': ['LICENSE'],
        },
    }


def write_lock(tmp_path, data):
    path = tmp_path / 'lock.json'
    path.write_text(json.dumps(data))
    return path


def test_accepts_complete_amd64_lock(tmp_path):
    lock = validator().load_lock(write_lock(tmp_path, valid_lock()), architecture='amd64')
    assert lock['python_version'] == '3.12.3'
    assert lock['build_jobs'] == 2


@pytest.mark.parametrize('field,value', [
    ('base_digest', 'latest'), ('apt_snapshot', 'latest'), ('build_jobs', 8),
    ('python_version', '3.13.0'), ('base_image', 'ubuntu:latest'),
])
def test_rejects_unpinned_input(tmp_path, field, value):
    lock = valid_lock()
    lock[field] = value
    with pytest.raises(ValueError):
        validator().load_lock(write_lock(tmp_path, lock), architecture='amd64')


@pytest.mark.parametrize('component', ['openvaf', 'ngspice'])
@pytest.mark.parametrize('field,value', [('commit', '0' * 40), ('archive_sha256', ''),
                                         ('source_url', 'https://example.org/latest.tar.gz'),
                                         ('notices', []), ('notices', ['../LICENSE'])])
def test_rejects_wrong_tool_identity_or_missing_notice(tmp_path, component, field, value):
    lock = valid_lock()
    lock[component][field] = value
    with pytest.raises(ValueError):
        validator().load_lock(write_lock(tmp_path, lock), architecture='amd64')


def test_rejects_duplicate_key(tmp_path):
    path = write_lock(tmp_path, valid_lock())
    path.write_text(path.read_text().replace('"schema_version": 1', '"schema_version": 1, "schema_version": 1'))
    with pytest.raises(ValueError, match='duplicate'):
        validator().load_lock(path, architecture='amd64')


def test_rejects_unsupported_architecture(tmp_path):
    with pytest.raises(ValueError, match='architecture'):
        validator().load_lock(write_lock(tmp_path, valid_lock()), architecture='arm64')


@pytest.mark.parametrize('packages', [{}, {'runtime': {}, 'build': {}},
                                     {'runtime': {'python3': 'latest'}, 'build': {'rustc': '>=1.75'}}])
def test_rejects_unresolved_packages(tmp_path, packages):
    lock = valid_lock()
    lock['packages'] = packages
    with pytest.raises(ValueError):
        validator().load_lock(write_lock(tmp_path, lock), architecture='amd64')


def test_archive_verification_rejects_changed_download(tmp_path):
    archive = tmp_path / 'archive.tar.gz'
    archive.write_bytes(b'verified source')
    expected = hashlib.sha256(b'verified source').hexdigest()
    validator().verify_archive(archive, expected)
    archive.write_bytes(b'changed source')
    with pytest.raises(ValueError, match='checksum'):
        validator().verify_archive(archive, expected)


def test_rejects_unverified_certificate_bootstrap(tmp_path):
    lock = valid_lock()
    lock['ca_bootstrap']['sha256'] = ''
    with pytest.raises(ValueError):
        validator().load_lock(write_lock(tmp_path, lock), architecture='amd64')


def native_tree(tmp_path):
    root = tmp_path / 'native'
    for filename in (
        'tools/openvaf/bin/openvaf', 'tools/ngspice-baseline/bin/ngspice',
        'tools/ngspice-baseline/lib/libngspice.so',
        'tools/ngspice-storage/lib/libngspice.so',
        'tools/openvaf/share/LICENSE', 'tools/openvaf/share/openvaf-gvn-call-equality.patch',
        'tools/openvaf/share/openvaf-idt-initial-condition.patch',
        'tools/openvaf/share/gvn-tests.log', 'tools/ngspice-baseline/share/COPYING',
        'tools/ngspice-storage/share/ngspice-COPYING',
        'tools/fst/bin/amsforge-fst-writer', 'tools/fst/bin/amsforge-fst-read',
        'tools/fst/lib/libfst.so.1', 'tools/fst/share/LICENSE', 'tools/fst/share/fst-identity.json',
        'toolchain/build-packages.txt', 'toolchain/runtime-packages.txt',
    ):
        path = root / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(filename + '\n')
    (root / 'tools/openvaf/share/openvaf-gvn-call-equality.patch').write_bytes(b'gvn equality correction\n')
    (root / 'tools/openvaf/share/openvaf-idt-initial-condition.patch').write_bytes(b'idt integral correction\n')
    (root / 'tools/openvaf/share/gvn-tests.log').write_text('test result: ok. 6 passed; 0 failed; 0 ignored; 0 measured; 7 filtered out\n')
    source = json.loads((ROOT / 'docker/ngspice/source.json').read_text())
    source['source_archive_sha256'] = valid_lock()['ngspice']['archive_sha256']
    (root / 'toolchain/ngspice-source.json').write_text(json.dumps(source))
    from amsforge.backends.ngspice.storage import _BUILD_IDENTITY
    from amsforge.backends.ngspice.discontinuity import _IDENTITY as discontinuity
    from amsforge.backends.ngspice.crossing import _IDENTITY as crossing
    library = root / 'tools/ngspice-storage/lib/libngspice.so'
    for role, identity in [('storage', _BUILD_IDENTITY), ('discontinuity', discontinuity), ('crossing', crossing)]:
        data = {**identity, 'source_archive_sha256': source['source_archive_sha256'],
                'library_sha256': hashlib.sha256(library.read_bytes()).hexdigest()}
        Path(str(library) + f'.{role}.json').write_text(json.dumps(data))
    from amsforge.backends.ngspice.source_cross import _SOURCE_IDENTITY, _QUALIFICATION_SHA256
    qualified={**_SOURCE_IDENTITY,'source_archive_sha256':source['source_archive_sha256'],
               'library_sha256':hashlib.sha256(library.read_bytes()).hexdigest(),
               'physical_probes':dict(smooth='a'*64,zero_plateau='b'*64,capacity='c'*64,qualification_sha256=_QUALIFICATION_SHA256)}
    Path(str(library)+'.source-cross.json').write_text(json.dumps(qualified))
    return root


def test_native_record_rejects_binary_and_lock_drift(tmp_path):
    module = validator()
    root = native_tree(tmp_path)
    lock_path = write_lock(tmp_path, valid_lock())
    record = tmp_path / 'record.json'
    assert hasattr(module, 'make_record'), 'native identity record is missing'
    record.write_text(json.dumps(module.make_record(root, lock_path)))
    module.verify_record(record, lock_path, root)
    (root / 'tools/openvaf/bin/openvaf').write_text('changed executable')
    with pytest.raises(ValueError, match='checksum'):
        module.verify_record(record, lock_path, root)
    (root / 'tools/openvaf/bin/openvaf').write_text('tools/openvaf/bin/openvaf\n')
    lock = valid_lock()
    lock['apt_snapshot'] = '20250116T000000Z'
    lock['ca_bootstrap']['url'] = lock['ca_bootstrap']['url'].replace('20250115', '20250116')
    lock_path.write_text(json.dumps(lock))
    with pytest.raises(ValueError, match='lock'):
        module.verify_record(record, lock_path, root)


def test_native_record_rejects_missing_capability_files_and_unsafe_paths(tmp_path):
    module = validator()
    root = native_tree(tmp_path)
    lock_path = write_lock(tmp_path, valid_lock())
    assert hasattr(module, 'make_record'), 'native identity record is missing'
    (root / 'tools/ngspice-storage/lib/libngspice.so').unlink()
    with pytest.raises(ValueError, match='missing'):
        module.make_record(root, lock_path)


def test_native_input_digest_changes_when_build_inputs_change(tmp_path):
    module = validator()
    assert hasattr(module, 'input_digest'), 'native build input identity is missing'
    docker = tmp_path / 'docker'
    (docker / 'toolchain').mkdir(parents=True)
    (docker / 'ngspice').mkdir()
    for name in ('toolchain.py', 'toolchain.lock.json', 'toolchain/Dockerfile', 'ngspice/source.json'):
        (docker / name).write_text(name)
    first = module.input_digest(tmp_path)
    (docker / 'toolchain/Dockerfile').write_text('changed compiler configuration')
    assert module.input_digest(tmp_path) != first
    before_patch = module.input_digest(tmp_path)
    (docker / 'toolchain/openvaf-gvn-call-equality.patch').write_text('optimizer correction')
    assert module.input_digest(tmp_path) != before_patch
    (tmp_path / 'unrelated-source.txt').write_text('application-only revision')
    second = module.input_digest(tmp_path)
    assert second == module.input_digest(tmp_path)


@pytest.mark.parametrize('missing', ['libpolly-16-dev', 'zlib1g-dev'])
def test_rejects_incomplete_static_llvm_build_dependencies(tmp_path, missing):
    lock = valid_lock()
    del lock['packages']['build'][missing]
    with pytest.raises(ValueError, match='LLVM'):
        validator().load_lock(write_lock(tmp_path, lock), architecture='amd64')


def test_rejects_missing_physical_measurement_utility(tmp_path):
    lock = valid_lock()
    lock['packages']['runtime'].pop('time', None)
    with pytest.raises(ValueError, match='measurement'):
        validator().load_lock(write_lock(tmp_path, lock), architecture='amd64')


@pytest.mark.parametrize('role', ['storage', 'discontinuity', 'crossing'])
@pytest.mark.parametrize('change', ['missing', 'invalid', 'binary-drift'])
def test_native_record_requires_verified_production_capabilities(tmp_path, role, change):
    module = validator()
    root = native_tree(tmp_path)
    library = root / 'tools/ngspice-storage/lib/libngspice.so'
    path = Path(str(library) + f'.{role}.json')
    if change == 'missing':
        path.unlink()
    else:
        data = json.loads(path.read_text())
        data['capability' if change == 'invalid' else 'library_sha256'] = 'bad' if change == 'invalid' else '0' * 64
        path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match='capability'):
        module.make_record(root, write_lock(tmp_path, valid_lock()))


def test_native_record_binds_actual_python_binary(tmp_path, monkeypatch):
    module = validator()
    root = native_tree(tmp_path)
    python = tmp_path / 'python'
    python.write_bytes(b'python binary one')
    monkeypatch.setattr(module.sys, 'executable', str(python))
    lock = write_lock(tmp_path, valid_lock())
    record = tmp_path / 'record.json'
    data = module.make_record(root, lock)
    assert data['python_binary']['sha256'] == hashlib.sha256(python.read_bytes()).hexdigest()
    record.write_text(json.dumps(data))
    python.write_bytes(b'python binary two')
    with pytest.raises(ValueError, match='checksum'):
        module.verify_record(record, lock, root)


@pytest.mark.parametrize('damage',['missing','patch','binary','qualification','probe'])
def test_production_record_requires_source_cross_qualification(tmp_path,damage):
    module=validator();root=native_tree(tmp_path)
    library=root/'tools/ngspice-storage/lib/libngspice.so'
    source=json.loads((root/'toolchain/ngspice-source.json').read_text())
    from amsforge.backends.ngspice.source_cross import _SOURCE_IDENTITY, _QUALIFICATION_SHA256
    block={**_SOURCE_IDENTITY,'source_archive_sha256':source['source_archive_sha256'],
           'library_sha256':hashlib.sha256(library.read_bytes()).hexdigest(),
           'physical_probes':dict(smooth='a'*64,zero_plateau='b'*64,capacity='c'*64,qualification_sha256=_QUALIFICATION_SHA256)}
    path=Path(str(library)+'.source-cross.json')
    if damage=='patch':block['source_cross_patch_sha256']='0'*64
    if damage=='binary':block['library_sha256']='0'*64
    if damage=='qualification':block['physical_probes']['qualification_sha256']='0'*64
    if damage=='probe':block['physical_probes'].pop('smooth')
    if damage=='missing':path.unlink()
    else:path.write_text(json.dumps(block))
    with pytest.raises(ValueError,match='capability'):module.make_record(root,write_lock(tmp_path,valid_lock()))


@pytest.mark.parametrize('value',[None,'','a'*12,'g'*64,True])
def test_rejects_missing_or_malformed_openvaf_semantic_patch_pin(tmp_path,value):
    lock=valid_lock()
    if value is None: lock['openvaf'].pop('gvn_patch_sha256')
    else: lock['openvaf']['gvn_patch_sha256']=value
    with pytest.raises(ValueError,match='gvn_patch_sha256'):
        validator().load_lock(write_lock(tmp_path,lock),architecture='amd64')


@pytest.mark.parametrize('value',[None,'','a'*12,'g'*64,True])
def test_rejects_missing_or_malformed_openvaf_idt_patch_pin(tmp_path,value):
    lock=valid_lock()
    if value is None: lock['openvaf'].pop('idt_patch_sha256')
    else: lock['openvaf']['idt_patch_sha256']=value
    with pytest.raises(ValueError,match='idt_patch_sha256'):
        validator().load_lock(write_lock(tmp_path,lock),architecture='amd64')


@pytest.mark.parametrize('damage',['missing','changed','lock'])
def test_native_record_requires_locked_openvaf_idt_patch(tmp_path,damage):
    module=validator();root=native_tree(tmp_path);lock=valid_lock()
    patch=root/'tools/openvaf/share/openvaf-idt-initial-condition.patch'
    if damage=='missing': patch.unlink()
    elif damage=='changed': patch.write_bytes(b'different patch')
    else: lock['openvaf']['idt_patch_sha256']='0'*64
    with pytest.raises(ValueError,match='OpenVAF|native toolchain file'):
        module.make_record(root,write_lock(tmp_path,lock))


@pytest.mark.parametrize('damage',['missing','changed','lock','tests'])
def test_native_record_requires_locked_openvaf_correction(tmp_path,damage):
    module=validator();root=native_tree(tmp_path);lock=valid_lock()
    patch=root/'tools/openvaf/share/openvaf-gvn-call-equality.patch'
    if damage=='missing': patch.unlink()
    elif damage=='changed': patch.write_bytes(b'different patch')
    elif damage=='lock': lock['openvaf']['gvn_patch_sha256']='0'*64
    else: (root/'tools/openvaf/share/gvn-tests.log').write_text('test result: ok. 0 passed; 0 failed; 6 filtered out\n')
    with pytest.raises(ValueError,match='OpenVAF|native toolchain file'):
        module.make_record(root,write_lock(tmp_path,lock))


def test_openvaf_build_rejects_changed_semantic_patch_before_application(tmp_path):
    import io
    import os
    import shutil
    import subprocess
    import sys
    import tarfile
    docker=tmp_path/'docker';scripts=docker/'toolchain';scripts.mkdir(parents=True)
    for name in ('build-openvaf.sh','openvaf-clang.patch','openvaf-idt-initial-condition.patch'):
        shutil.copy2(ROOT/'docker/toolchain'/name,scripts/name)
    shutil.copy2(ROOT/'docker/toolchain.py',docker/'toolchain.py')
    (scripts/'openvaf-gvn-call-equality.patch').write_bytes(b'changed semantic patch')
    archive=tmp_path/'source.tar.gz';cargo=b'locked dependencies\n'
    with tarfile.open(archive,'w:gz') as target:
        member=tarfile.TarInfo('source/Cargo.lock');member.size=len(cargo)
        target.addfile(member,io.BytesIO(cargo))
    lock=valid_lock();lock['openvaf'].update(
        archive_sha256=hashlib.sha256(archive.read_bytes()).hexdigest(),
        cargo_lock_sha256=hashlib.sha256(cargo).hexdigest(),
        patch_sha256=hashlib.sha256((scripts/'openvaf-clang.patch').read_bytes()).hexdigest(),
        idt_patch_sha256=hashlib.sha256((scripts/'openvaf-idt-initial-condition.patch').read_bytes()).hexdigest())
    (docker/'toolchain.lock.json').write_text(json.dumps(lock))
    commands=tmp_path/'commands';commands.mkdir();curl=commands/'curl'
    curl.write_text('#!'+sys.executable+'\nimport shutil,sys\nshutil.copyfile('+repr(str(archive))+',sys.argv[sys.argv.index("--output")+1])\n')
    curl.chmod(0o755)
    run=subprocess.run(['sh',str(scripts/'build-openvaf.sh')],env={**os.environ,'PATH':str(commands)+':'+os.environ['PATH']},capture_output=True,text=True)
    assert run.returncode!=0
    assert 'OpenVAF gvn_patch_sha256 mismatch' in run.stderr


def test_openvaf_build_rejects_changed_idt_patch_before_application(tmp_path):
    import io
    import os
    import shutil
    import subprocess
    import sys
    import tarfile
    docker=tmp_path/'docker';scripts=docker/'toolchain';scripts.mkdir(parents=True)
    for name in ('build-openvaf.sh','openvaf-clang.patch','openvaf-gvn-call-equality.patch'):
        shutil.copy2(ROOT/'docker/toolchain'/name,scripts/name)
    shutil.copy2(ROOT/'docker/toolchain.py',docker/'toolchain.py')
    (scripts/'openvaf-idt-initial-condition.patch').write_bytes(b'changed idt patch')
    archive=tmp_path/'source.tar.gz';cargo=b'locked dependencies\n'
    with tarfile.open(archive,'w:gz') as target:
        member=tarfile.TarInfo('source/Cargo.lock');member.size=len(cargo)
        target.addfile(member,io.BytesIO(cargo))
    lock=valid_lock();lock['openvaf'].update(
        archive_sha256=hashlib.sha256(archive.read_bytes()).hexdigest(),
        cargo_lock_sha256=hashlib.sha256(cargo).hexdigest(),
        patch_sha256=hashlib.sha256((scripts/'openvaf-clang.patch').read_bytes()).hexdigest(),
        gvn_patch_sha256=hashlib.sha256((scripts/'openvaf-gvn-call-equality.patch').read_bytes()).hexdigest())
    (docker/'toolchain.lock.json').write_text(json.dumps(lock))
    commands=tmp_path/'commands';commands.mkdir();curl=commands/'curl'
    curl.write_text('#!'+sys.executable+'\nimport shutil,sys\nshutil.copyfile('+repr(str(archive))+',sys.argv[sys.argv.index("--output")+1])\n')
    curl.chmod(0o755)
    run=subprocess.run(['sh',str(scripts/'build-openvaf.sh')],env={**os.environ,'PATH':str(commands)+':'+os.environ['PATH']},capture_output=True,text=True)
    assert run.returncode!=0
    assert 'OpenVAF idt_patch_sha256 mismatch' in run.stderr


def test_openvaf_regression_build_respects_two_job_limit(tmp_path):
    import io
    import os
    import shutil
    import subprocess
    import sys
    import tarfile
    docker = tmp_path / 'docker'
    scripts = docker / 'toolchain'
    scripts.mkdir(parents=True)
    shutil.copy2(ROOT / 'docker/toolchain/build-openvaf.sh', scripts / 'build-openvaf.sh')
    shutil.copy2(ROOT / 'docker/toolchain.py', docker / 'toolchain.py')
    cargo_lock = b'locked dependencies\n'
    archive = tmp_path / 'source.tar.gz'
    with tarfile.open(archive, 'w:gz') as target:
        for name, data in [('Cargo.lock', cargo_lock), ('clang.txt', b'before\n'), ('gvn.txt', b'before\n'), ('idt.txt', b'before\n')]:
            member = tarfile.TarInfo('source/' + name)
            member.size = len(data)
            target.addfile(member, io.BytesIO(data))
    lock = valid_lock()
    lock['openvaf'].update(archive_sha256=hashlib.sha256(archive.read_bytes()).hexdigest(),
                           cargo_lock_sha256=hashlib.sha256(cargo_lock).hexdigest())
    for filename, source, field in [('openvaf-clang.patch', 'clang.txt', 'patch_sha256'),
                                     ('openvaf-gvn-call-equality.patch', 'gvn.txt', 'gvn_patch_sha256'),
                                     ('openvaf-idt-initial-condition.patch', 'idt.txt', 'idt_patch_sha256')]:
        patch = f'--- a/{source}\n+++ b/{source}\n@@ -1 +1 @@\n-before\n+after\n'
        (scripts / filename).write_text(patch)
        lock['openvaf'][field] = hashlib.sha256(patch.encode()).hexdigest()
    (docker / 'toolchain.lock.json').write_text(json.dumps(lock))
    commands = tmp_path / 'commands'
    commands.mkdir()
    invocation = tmp_path / 'cargo-test.json'
    stubs = {
        'curl': 'import shutil,sys\nshutil.copyfile(' + repr(str(archive)) + ',sys.argv[sys.argv.index("--output")+1])\n',
        'cc': '',
        'cargo': 'import json,sys\nfrom pathlib import Path\nif sys.argv[1] == "test":\n Path(' + repr(str(invocation)) + ').write_text(json.dumps(sys.argv[1:]))\n sys.exit(77)\n',
    }
    for name, body in stubs.items():
        command = commands / name
        command.write_text('#!' + sys.executable + '\n' + body)
        command.chmod(0o755)
    run = subprocess.run(['sh', str(scripts / 'build-openvaf.sh')],
                         env={**os.environ, 'PATH': str(commands) + ':' + os.environ['PATH']},
                         capture_output=True, text=True)
    # Stop at the compiler stub before any installation under /opt.
    assert run.returncode != 0
    args = json.loads(invocation.read_text())
    assert '-j2' in args
