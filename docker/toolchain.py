#!/usr/bin/env python3
# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Validate immutable native tool inputs before container construction."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import platform
from pathlib import Path

COMMITS = {
    'openvaf': ('dwarning/OpenVAF', '2ab0d05fcf9ffd21cc5f49022b7624224cb96b1f'),
    'ngspice': ('imr/ngspice', '80d22fc802557f8068d83637be905e1536e1c2a4'),
    'libfst': ('gtkwave/libfst', '518618135dea24344fb5499132e1d0da2e80dd7a'),
}


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f'duplicate toolchain key: {key}')
        result[key] = value
    return result


def _require(condition, description):
    if not condition:
        raise ValueError(f'invalid toolchain lock: {description}')


def _hash(value):
    return isinstance(value, str) and re.fullmatch('[0-9a-f]{64}', value) is not None


def load_lock(path: Path, *, architecture: str) -> dict:
    """Load supported pinned inputs, rejecting unresolved or changed contracts."""
    try:
        lock = json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=_unique_pairs)
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f'cannot read toolchain lock: {exc}') from exc
    _require(isinstance(lock, dict), 'expected an object')
    _require(lock.get('schema_version') == 1, 'schema version')
    _require(architecture == lock.get('architecture') == 'amd64', 'unsupported architecture')
    _require(lock.get('base_image') == 'docker.io/library/ubuntu:noble-20241015', 'base image')
    digest = lock.get('base_digest', '')
    _require(isinstance(digest, str) and digest.startswith('sha256:') and _hash(digest[7:]), 'base digest')
    _require(isinstance(lock.get('apt_snapshot'), str) and
             re.fullmatch(r'20[0-9]{6}T[0-9]{6}Z', lock['apt_snapshot']) is not None, 'apt snapshot')
    _require(lock.get('apt_suites') == ['noble', 'noble-updates', 'noble-security'], 'apt suites')
    ca = lock.get('ca_bootstrap')
    _require(isinstance(ca, dict) and _hash(ca.get('sha256')), 'CA bootstrap checksum')
    _require(ca.get('url') == f"https://snapshot.ubuntu.com/ubuntu/{lock['apt_snapshot']}/pool/main/c/ca-certificates/ca-certificates_20240203_all.deb", 'CA bootstrap URL')
    _require(lock.get('python_version') == '3.12.3', 'Python version')
    _require(type(lock.get('build_jobs')) is int and lock['build_jobs'] == 2, 'native build job limit')
    packages = lock.get('packages')
    _require(isinstance(packages, dict) and set(packages) == {'build', 'runtime'}, 'package groups')
    for group in ('build', 'runtime'):
        rows = packages[group]
        _require(isinstance(rows, dict) and bool(rows), f'{group} packages')
        for name, version in rows.items():
            _require(re.fullmatch(r'[a-z0-9][a-z0-9+.-]*', name) is not None, 'package name')
            _require(isinstance(version, str) and re.fullmatch(r'[0-9][a-zA-Z0-9.+:~_-]*', version) is not None,
                     f'unpinned version for {name}')
    _require({'llvm-16-dev', 'clang-16', 'lld-16', 'libpolly-16-dev', 'zlib1g-dev'}.issubset(packages['build']), 'incomplete static LLVM dependencies')
    _require('time' in packages['runtime'], 'missing physical measurement utility')
    for name, (repository, commit) in COMMITS.items():
        tool = lock.get(name)
        _require(isinstance(tool, dict), f'{name} identity')
        _require(tool.get('commit') == commit, f'{name} source commit')
        _require(tool.get('source_url') == f'https://codeload.github.com/{repository}/tar.gz/{commit}',
                 f'{name} source URL')
        _require(_hash(tool.get('archive_sha256')), f'{name} archive checksum')
        notices = tool.get('notices')
        _require(isinstance(notices, list) and bool(notices), f'{name} notices')
        for notice in notices:
            _require(isinstance(notice, str) and bool(notice) and not Path(notice).is_absolute()
                     and '..' not in Path(notice).parts, f'{name} unsafe notice path')
    _require(lock['openvaf'].get('version') == '23.5.0', 'OpenVAF version')
    for field in ('cargo_lock_sha256', 'patch_sha256', 'gvn_patch_sha256', 'idt_patch_sha256'):
        _require(_hash(lock['openvaf'].get(field)), f'OpenVAF {field}')
    return lock


def verify_archive(path: Path, expected_sha256: str) -> None:
    """Require the actual download to match a valid locked checksum."""
    _require(_hash(expected_sha256), 'archive checksum')
    with path.open('rb') as stream:
        actual = hashlib.file_digest(stream, 'sha256').hexdigest()
    if actual != expected_sha256:
        raise ValueError(f'archive checksum mismatch: {path.name}')




def input_digest(context: Path) -> str:
    """Identify only native build inputs, independent from application revision."""
    root = context / 'docker'
    files = [root / 'toolchain.py', root / 'toolchain.lock.json']
    files += sorted((root / 'toolchain').rglob('*')) + sorted((root / 'ngspice').rglob('*'))
    files += sorted((context / 'native/fst').rglob('*'))
    digest = hashlib.sha256()
    for path in files:
        if not path.is_file():
            continue
        relative = path.relative_to(context).as_posix().encode()
        digest.update(len(relative).to_bytes(8, 'big'))
        digest.update(relative)
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    if not (root / 'toolchain/Dockerfile').is_file() or not (root / 'ngspice/source.json').is_file():
        raise ValueError('missing native build inputs')
    return digest.hexdigest()


_REQUIRED_NATIVE_FILES = (
    'tools/openvaf/bin/openvaf', 'tools/ngspice-baseline/bin/ngspice',
    'tools/ngspice-baseline/lib/libngspice.so', 'tools/ngspice-storage/lib/libngspice.so',
    'tools/openvaf/share/LICENSE', 'tools/ngspice-baseline/share/COPYING',
    'tools/openvaf/share/openvaf-gvn-call-equality.patch', 'tools/openvaf/share/gvn-tests.log',
    'tools/openvaf/share/openvaf-idt-initial-condition.patch',
    'tools/ngspice-storage/share/ngspice-COPYING',
    'tools/fst/bin/amsforge-fst-writer', 'tools/fst/bin/amsforge-fst-read',
    'tools/fst/lib/libfst.so.1', 'tools/fst/share/LICENSE', 'tools/fst/share/fst-identity.json',
    'toolchain/build-packages.txt', 'toolchain/runtime-packages.txt',
)


def verify_production_capabilities(root: Path, lock: dict) -> None:
    """Require all downstream capability manifests against the actual library."""
    try:
        source = json.loads((root / 'toolchain/ngspice-source.json').read_text(), object_pairs_hook=_unique_pairs)
        if source['upstream_revision'] != lock['ngspice']['commit'] or source['source_archive_sha256'] != lock['ngspice']['archive_sha256']:
            raise ValueError('native source identity mismatch')
        library = (root / 'tools/ngspice-storage/lib/libngspice.so').resolve(strict=True)
        digest = hashlib.sha256(library.read_bytes()).hexdigest()
        common = {key: source[key] for key in ('schema_version', 'upstream_revision', 'source_archive_sha256', 'configure_args')}
        storage = {**common, 'capability': 'circuit-scoped-save-none-v2', 'patch_sha256': source['patch_sha256'], 'library_sha256': digest}
        discontinuity = {**common, 'capability': 'external-discontinuity-v1', 'storage_patch_sha256': source['patch_sha256'],
                         'discontinuity_patch_sha256': source['discontinuity_patch_sha256'], 'library_sha256': digest}
        crossing = {**discontinuity, 'capability': 'accepted-crossing-refinement-v1', 'crossing_patch_sha256': source['crossing_patch_sha256']}
        source_cross={**crossing,'capability':'source-cross-events-v1',
                      'source_cross_patch_sha256':source['source_cross_patch_sha256'],
                      'lifecycle':'persistent-accepted-strict-side-v1'}
        qualification=json.loads(Path(str(library)+'.source-cross.json').read_text(),object_pairs_hook=_unique_pairs)
        probes=qualification.pop('physical_probes',None)
        if qualification!=source_cross or type(qualification.get('schema_version')) is not int:
            raise ValueError('invalid source cross sidecar identity')
        if type(probes) is not dict or set(probes)!={'smooth','zero_plateau','capacity','qualification_sha256'} or any(not _hash(v) for v in probes.values()):
            raise ValueError('invalid source cross physical qualification')
        if probes['qualification_sha256']!='0dc3f76cc3872715fc77189fb6465e3113c5110669afad8d806c1b2928b120be':
            raise ValueError('unrecognized source cross qualification route')
        for role, expected in [('storage', storage), ('discontinuity', discontinuity), ('crossing', crossing)]:
            actual = json.loads(Path(str(library) + f'.{role}.json').read_text(), object_pairs_hook=_unique_pairs)
            if actual != expected or type(actual.get('schema_version')) is not int:
                raise ValueError(f'invalid {role} sidecar identity')
    except (OSError, KeyError, TypeError, ValueError) as exc:
        raise ValueError(f'invalid production capability: {exc}') from exc


def verify_openvaf_correction(root: Path, lock: dict) -> None:
    """Join the installed optimizer correction and passing build tests to the pin."""
    share = root / 'tools/openvaf/share'
    patch = share / 'openvaf-gvn-call-equality.patch'
    if hashlib.sha256(patch.read_bytes()).hexdigest() != lock['openvaf']['gvn_patch_sha256']:
        raise ValueError('OpenVAF gvn_patch_sha256 mismatch')
    idt_patch = share / 'openvaf-idt-initial-condition.patch'
    if hashlib.sha256(idt_patch.read_bytes()).hexdigest() != lock['openvaf']['idt_patch_sha256']:
        raise ValueError('OpenVAF idt_patch_sha256 mismatch')
    results = re.findall(r'^test result: (.+)$', (share / 'gvn-tests.log').read_text(), re.MULTILINE)
    if len(results) != 1 or not results[0].startswith('ok. 6 passed; 0 failed;'):
        raise ValueError('OpenVAF call-equality regression did not pass')


def make_record(root: Path, lock_path: Path) -> dict:
    """Bind installed native files and dependency inventories to locked inputs."""
    lock = load_lock(lock_path, architecture='amd64')
    for relative in _REQUIRED_NATIVE_FILES:
        if not (root / relative).is_file():
            raise ValueError(f'missing native toolchain file: {relative}')
    verify_openvaf_correction(root, lock)
    verify_production_capabilities(root, lock)
    python_path = Path(sys.executable).resolve(strict=True)
    python_binary = {'path': str(python_path), 'sha256': hashlib.sha256(python_path.read_bytes()).hexdigest(),
                     'version': platform.python_version()}
    files = {}
    for directory in ('tools', 'toolchain'):
        for path in sorted((root / directory).rglob('*')):
            if path.is_file():
                if not path.resolve().is_relative_to(root.resolve()):
                    raise ValueError(f'unsafe native symlink: {path}')
                files[path.relative_to(root).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return {'schema_version': 1, 'architecture': lock['architecture'],
            'python_version': lock['python_version'], 'python_binary': python_binary,
            'lock_sha256': hashlib.sha256(lock_path.read_bytes()).hexdigest(), 'files': files}


def verify_record(record_path: Path, lock_path: Path, root: Path) -> dict:
    """Reject a reused runtime with different inputs, missing files or changed binaries."""
    try:
        recorded = json.loads(record_path.read_text(), object_pairs_hook=_unique_pairs)
    except (OSError, ValueError) as exc:
        raise ValueError(f'invalid native toolchain record: {exc}') from exc
    actual = make_record(root, lock_path)
    if not isinstance(recorded, dict) or recorded.get('lock_sha256') != actual['lock_sha256']:
        raise ValueError('native toolchain lock mismatch')
    if recorded != actual:
        raise ValueError('native toolchain file checksum or identity mismatch')
    return recorded

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    validate = commands.add_parser('validate')
    validate.add_argument('--lock', type=Path, required=True)
    validate.add_argument('--architecture', required=True)
    archive = commands.add_parser('verify-archive')
    archive.add_argument('--path', type=Path, required=True)
    archive.add_argument('--sha256', required=True)
    for name in ('record', 'verify-record', 'verify-environment'):
        native = commands.add_parser(name)
        native.add_argument('--root', type=Path, required=True)
        native.add_argument('--lock', type=Path, required=True)
        native.add_argument('--record', type=Path, required=True)
    inputs = commands.add_parser('input-digest')
    inputs.add_argument('--context', type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == 'validate':
            load_lock(args.lock, architecture=args.architecture)
        elif args.command == 'verify-archive':
            verify_archive(args.path, args.sha256)
        elif args.command == 'input-digest':
            print(input_digest(args.context))
        elif args.command == 'record':
            args.record.write_text(json.dumps(make_record(args.root, args.lock), indent=2, sort_keys=True) + '\n')
        else:
            verify_record(args.record, args.lock, args.root)
            if args.command == 'verify-environment':
                source = args.lock.parent.parent
                expected_inputs = (args.root / 'toolchain/input-sha256.txt').read_text().strip()
                if input_digest(source) != expected_inputs:
                    raise ValueError('native build input digest mismatch')
                lock = load_lock(args.lock, architecture='amd64')
                print(lock['base_image'])
                print(lock['base_digest'])
                print(hashlib.sha256(args.lock.read_bytes()).hexdigest())
                print(hashlib.sha256(args.record.read_bytes()).hexdigest())
    except (OSError, ValueError) as exc:
        parser.exit(2, f'error: {exc}\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
