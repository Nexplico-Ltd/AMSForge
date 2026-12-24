# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Build the standalone worker with the declared compiler; never execute Python at runtime."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile
import tomllib
from amsforge.backends.ngspice.publish import _publish_new_directory
from scripts.release.build_rust_runtime import source_digest

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / 'native/cosim-worker'


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def tool_identity():
    pin = tomllib.loads((SOURCE / 'rust-toolchain.toml').read_text())['toolchain']['channel']
    versions = {name: subprocess.check_output([name, '--version'], text=True).strip() for name in ('rustc', 'cargo')}
    if any(value.split()[1] != pin for value in versions.values()):
        raise ValueError('Native worker compiler/cargo must match pin ' + pin)
    return versions


def inventory(metadata):
    return sorted((dict(name=p['name'], version=p['version'], license=p['license'], source=p['source'])
                   for p in metadata['packages']), key=lambda p: (p['name'], p['version']))


def verify_identity(identity, versions):
    expected = dict(worker_source_sha256=source_digest(SOURCE),
                    core_source_sha256=source_digest(ROOT / 'native/event-runtime'),
                    worker_cargo_lock_sha256=digest(SOURCE / 'Cargo.lock'),
                    core_cargo_lock_sha256=digest(ROOT / 'native/event-runtime/Cargo.lock'),
                    target='x86_64-unknown-linux-gnu', profile='release', compiler_pin_matches=True,
                    **versions)
    if any(identity.get(key) != value for key, value in expected.items()):
        raise ValueError('Native executable identity differs from the actual pinned release inputs.')


def build_worker(output, *, target_dir=None):
    output = Path(output).absolute()
    if output.exists() or output.is_symlink():
        raise ValueError('Native worker output already exists.')
    versions = tool_identity()
    manifest = SOURCE / 'Cargo.toml'
    metadata = json.loads(subprocess.check_output(['cargo', 'metadata', '--locked', '--offline',
        '--format-version', '1', '--manifest-path', str(manifest)], text=True))
    dependencies = inventory(metadata)
    expected = json.loads((SOURCE / 'dependencies.json').read_text())
    if dependencies != expected:
        raise ValueError('Native worker dependency/license inventory differs from the locked packages.')
    tree = subprocess.check_output(['cargo', 'tree', '--locked', '--offline', '--manifest-path', str(manifest)], text=True)
    if 'pyo3' in tree.lower():
        raise ValueError('Native worker dependency tree includes PyO3.')
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.native-worker-build-', dir=output.parent) as temporary:
        temporary = Path(temporary)
        target = Path(target_dir).absolute() if target_dir is not None else temporary / 'target'
        subprocess.run(['cargo', 'build', '--locked', '--offline', '--release', '--manifest-path', str(manifest),
                        '--target-dir', str(target)], check=True)
        executable = target / 'release/amsforge-cosim-worker'
        identity = json.loads(subprocess.check_output([str(executable), '--identity'], text=True))
        verify_identity(identity, versions)
        dynamic = subprocess.check_output(['readelf', '-d', str(executable)], text=True)
        linked = subprocess.check_output(['ldd', str(executable)], text=True)
        if 'libpython' in (dynamic + linked).lower():
            raise ValueError('Native worker links libpython.')
        stage = temporary / 'package'
        stage.mkdir()
        shutil.copy2(executable, stage / executable.name)
        (stage / 'identity.json').write_text(json.dumps(identity, sort_keys=True, indent=2) + '\n')
        (stage / 'dependency-tree.txt').write_text(tree)
        (stage / 'dependencies.json').write_text(json.dumps(dependencies, indent=2) + '\n')
        (stage / 'elf-dynamic.txt').write_text(dynamic)
        (stage / 'linked-libraries.txt').write_text(linked)
        libraries = {}
        for line in linked.splitlines():
            pieces = line.strip().split()
            path = pieces[2] if len(pieces) > 2 and pieces[1] == '=>' else (pieces[0] if pieces else '')
            if path.startswith('/'):
                library = Path(path).resolve(strict=True)
                libraries[path] = dict(resolved_path=str(library), sha256=digest(library))
        (stage / 'linked-identities.json').write_text(json.dumps(libraries, sort_keys=True, indent=2) + '\n')
        with tarfile.open(stage / 'source-and-licenses.tar.gz', 'w:gz') as archive:
            archive.add(Path(__file__), arcname='scripts/release/build_cosim_worker.py', recursive=False)
            for root in (SOURCE, ROOT / 'native/event-runtime'):
                for path in sorted(root.rglob('*')):
                    if any(part in ('target', 'dist', '.git', '__pycache__') for part in path.relative_to(root).parts):
                        continue
                    if path.is_symlink():
                        raise ValueError('Native build source must not contain symlinks.')
                    if path.is_file():
                        archive.add(path, arcname=str(path.relative_to(ROOT)), recursive=False)
            for package in metadata['packages']:
                if package['source'] is None:
                    continue
                base = Path(package['manifest_path']).parent
                for path in sorted(base.rglob('*')):
                    if path.is_file() and path.name.upper().startswith(('LICENSE', 'COPYING', 'NOTICE')):
                        archive.add(path, arcname='licenses/' + package['name'] + '-' + package['version'] + '/' + path.relative_to(base).as_posix(), recursive=False)
        files = {p.name: dict(sha256=digest(p), size=p.stat().st_size) for p in sorted(stage.iterdir())}
        (stage / 'package.json').write_text(json.dumps(dict(schema_version='1.0', files=files), indent=2) + '\n')
        _publish_new_directory(stage, output)
    return identity


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--target-dir', type=Path)
    args = parser.parse_args(argv)
    build_worker(args.output, target_dir=args.target_dir)


if __name__ == '__main__':
    main()
