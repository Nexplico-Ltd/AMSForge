# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Build and inspect the separately installed, locked optional Rust distribution."""
import argparse
import base64
import csv
from email.parser import Parser
import hashlib
import io
import json
import os
from pathlib import Path,PurePosixPath
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import tomllib
import zipfile
from amsforge.backends.ngspice.publish import _publish_new_directory

ROOT=Path(__file__).resolve().parents[2]


def digest(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def source_digest(source:Path)->str:
    value=hashlib.sha256()
    for path in sorted(Path(source).rglob('*')):
        relative=path.relative_to(source)
        if any(p in ('target','dist','.git','__pycache__') for p in relative.parts):continue
        if path.is_symlink():raise ValueError('Rust source inputs must not be symlinks.')
        if path.is_file():value.update(relative.as_posix().encode()+b'\0'+path.read_bytes()+b'\0')
    return value.hexdigest()


def build_identity(source:Path,*,require_pinned:bool=True)->dict:
    source=Path(source)
    pinned=tomllib.loads((source/'rust-toolchain.toml').read_text())['toolchain']['channel']
    rustc=subprocess.check_output(['rustc','--version'],text=True).strip()
    cargo=subprocess.check_output(['cargo','--version'],text=True).strip()
    if require_pinned and (rustc.split()[1]!=pinned or cargo.split()[1]!=pinned):
        raise ValueError('Rust compiler/cargo do not match the declared compiler pin '+pinned)
    target=next(line.split(': ',1)[1] for line in subprocess.check_output(['rustc','-vV'],text=True).splitlines() if line.startswith('host: '))
    if target!='x86_64-unknown-linux-gnu':raise ValueError('Optional runtime qualification requires Linux x86_64.')
    return dict(rustc=rustc,cargo=cargo,target=target,cargo_lock_sha256=digest(source/'Cargo.lock'),
                source_sha256=source_digest(source),build_requirements_sha256=digest(source/'build-requirements.lock'))


def _safe(name):
    path=PurePosixPath(name)
    if path.is_absolute() or '..' in path.parts or '\\' in name or any(p in ('target','dist','.git','.codex','.superpowers','__pycache__') for p in path.parts):
        raise ValueError('Unsafe optional distribution member: '+name)
    return path


def inspect_optional(wheel:Path,sdist:Path)->dict:
    with zipfile.ZipFile(wheel) as archive:
        names=[n for n in archive.namelist() if not n.endswith('/')]
        if len(names)!=len(set(names)):raise ValueError('Duplicate optional wheel member.')
        for name in names:
            _safe(name)
            if not (name.startswith('amsforge_rust_runtime/') or name.startswith('amsforge_rust_runtime-1.0.0.dist-info/')):
                raise ValueError('Unexpected optional wheel member: '+name)
        metadata_name='amsforge_rust_runtime-1.0.0.dist-info/METADATA'
        if metadata_name not in names:raise ValueError('Optional wheel metadata missing.')
        metadata=Parser().parsestr(archive.read(metadata_name).decode())
        if metadata['Name'].replace('_','-')!='amsforge-rust-runtime' or metadata['Version']!='1.0.0':raise ValueError('Optional wheel version mismatch.')
        if len([n for n in names if n.startswith('amsforge_rust_runtime/') and n.endswith('.so')])!=1:raise ValueError('Optional wheel must have one native module.')
        for license_name in ('LICENSE','NOTICE'):
            if not any(n.endswith('/licenses/'+license_name) for n in names):raise ValueError('Optional wheel license missing.')
    with tarfile.open(sdist,'r:gz') as archive:
        members=set();root=None
        for member in archive.getmembers():
            path=_safe(member.name)
            if root is None:root=path.parts[0]
            if path.parts[0]!=root:raise ValueError('Optional sdist has multiple roots.')
            if member.isdir():continue
            if not member.isfile() or path.suffix in ('.so','.dll','.pyd','.rlib','.o','.a'):raise ValueError('Optional sdist contains a non-source member.')
            relative=PurePosixPath(*path.parts[1:]).as_posix()
            if relative in members:raise ValueError('Duplicate optional sdist member.')
            members.add(relative)
        required={'Cargo.toml','Cargo.lock','pyproject.toml','rust-toolchain.toml','build-requirements.lock','LICENSE','NOTICE','src/lib.rs','src/python_bindings.rs','src/physical_program.rs'}
        if not required.issubset(members):raise ValueError('Optional sdist lacks locked build/source/license inputs.')
    return dict(version='1.0.0',wheel_sha256=digest(wheel),sdist_sha256=digest(sdist),wheel_members=sorted(names),sdist_members=sorted(members))


def _command(argv,cwd,env,log):
    with log.open('ab') as stream:
        stream.write((json.dumps(argv)+'\n').encode());stream.flush()
        subprocess.run(argv,cwd=cwd,env=env,stdout=stream,stderr=subprocess.STDOUT,check=True)


def _license_wheel(wheel,packages,stage):
    """Carry downloaded dependency notices in the actual wheel and its RECORD."""
    additions={};inventory=[]
    for package in packages:
        if package.get('source') is None:continue
        directory=Path(package['manifest_path']).parent
        retained=[]
        for path in sorted(directory.iterdir()):
            if path.is_file() and path.name.upper().startswith(('LICENSE','COPYING','NOTICE')):
                name=f"amsforge_rust_runtime-1.0.0.dist-info/licenses/third-party/{package['name']}-{package['version']}/{path.name}"
                additions[name]=path.read_bytes();retained.append(name)
        if not retained:raise ValueError('Dependency license text missing: '+package['name'])
        inventory.append(dict(name=package['name'],version=package['version'],license=package['license'],source=package['source'],notices=retained))
    with zipfile.ZipFile(wheel) as archive:entries={n:archive.read(n) for n in archive.namelist() if not n.endswith('/')}
    entries.update(additions)
    record='amsforge_rust_runtime-1.0.0.dist-info/RECORD'
    out=io.StringIO(newline='');writer=csv.writer(out,lineterminator='\n')
    for name,content in sorted(entries.items()):
        if name!=record:writer.writerow((name,'sha256='+base64.urlsafe_b64encode(hashlib.sha256(content).digest()).rstrip(b'=').decode(),len(content)))
    writer.writerow((record,'',''));entries[record]=out.getvalue().encode()
    temporary=wheel.with_suffix('.rewritten')
    with zipfile.ZipFile(temporary,'w',compression=zipfile.ZIP_DEFLATED) as archive:
        for name,content in sorted(entries.items()):
            info=zipfile.ZipInfo(name,date_time=(2025,1,15,0,0,0));info.compress_type=zipfile.ZIP_DEFLATED
            info.external_attr=0o100644 << 16
            archive.writestr(info,content)
    temporary.replace(wheel)
    (stage/'dependencies.json').write_text(json.dumps(inventory,indent=2)+'\n')


def build_optional(source:Path,output:Path,*,require_pinned:bool=True)->dict:
    source,output=Path(source).resolve(),Path(output).absolute()
    if output.exists() or output.is_symlink() or not output.parent.is_dir():raise ValueError('New output directory with existing parent required.')
    if output.is_relative_to(source):raise ValueError('Build output must be outside source inputs.')
    identity=build_identity(source,require_pinned=require_pinned)
    stage=Path(tempfile.mkdtemp(prefix='.'+output.name+'.rust-build-',dir=output.parent))
    started=time.monotonic()
    try:
        env=os.environ.copy()
        env.update(AMSFORGE_RUST_BUILD_IDENTITY=json.dumps(identity,sort_keys=True,separators=(',',':')),
                   PYO3_PYTHON=sys.executable,CARGO_BUILD_JOBS='2',SOURCE_DATE_EPOCH='1736899200',
                   RUSTFLAGS=f'--remap-path-prefix={source}=/amsforge/event-runtime -C target-cpu=x86-64')
        manifest=str(source/'Cargo.toml')
        _command([sys.executable,'-m','maturin','build','--manifest-path',manifest,'--release','--locked','--interpreter',sys.executable,'--out',str(stage)],source,env,stage/'build.log')
        _command([sys.executable,'-m','maturin','sdist','--manifest-path',manifest,'--out',str(stage)],source,env,stage/'build.log')
        metadata=json.loads(subprocess.check_output(['cargo','metadata','--manifest-path',manifest,'--locked','--offline','--format-version','1'],cwd=source,env=env))
        wheel=next(stage.glob('*.whl'));sdist=next(stage.glob('*.tar.gz'))
        _license_wheel(wheel,metadata['packages'],stage)
        report=inspect_optional(wheel,sdist)
        report.update(build_identity=identity,elapsed_seconds=time.monotonic()-started,qualification_compiler=require_pinned)
        (stage/'build.json').write_text(json.dumps(report,indent=2)+'\n')
        hashes={p.name:digest(p) for p in sorted(stage.iterdir()) if p.is_file()}
        (stage/'sha256.json').write_text(json.dumps(hashes,indent=2)+'\n')
        _publish_new_directory(stage,output)
        return report
    finally:
        if stage.exists():shutil.rmtree(stage)


def main(argv=None)->int:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir',type=Path,required=True)
    parser.add_argument('--source-dir',type=Path,default=ROOT/'native/event-runtime')
    parser.add_argument('--allow-development-compiler',action='store_true',help='unqualified local development build only')
    args=parser.parse_args(argv)
    try:
        build_optional(args.source_dir,args.output_dir,require_pinned=not args.allow_development_compiler)
        return 0
    except (ValueError,OSError,subprocess.CalledProcessError,StopIteration) as e:
        print('Optional Rust build: '+str(e),file=sys.stderr);return 2


if __name__=='__main__':raise SystemExit(main())
