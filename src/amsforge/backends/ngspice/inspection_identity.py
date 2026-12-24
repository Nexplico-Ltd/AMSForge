# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Passive checks of the selected pinned installation, without loading native code."""
import hashlib
import os
import stat
from pathlib import Path
from .inspection_evidence import (IdentitySnapshot, InspectionCheck, MAX_BYTES,
                                  empty_identity, load_inspection_policy, read_json, canonical)
from .storage import verify_storage_capability
from .discontinuity import verify_discontinuity_capability
from .crossing import verify_crossing_capability
from .source_cross import verify_source_cross_capability
from .shared import NgspiceLibraryError


def file_digest(path: Path) -> str:
    if not path.is_file(): raise ValueError('expected regular file')
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024*1024), b''): h.update(chunk)
    return h.hexdigest()


def metadata(path: Path):
    descriptor=os.open(path,os.O_RDONLY|os.O_NONBLOCK)
    with os.fdopen(descriptor,'rb') as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode): raise ValueError('metadata must be a regular file')
        return read_json(stream.read(MAX_BYTES+1))


def installation_root(library: Path) -> Path:
    prefix = library.parent.parent
    if prefix.name != 'ngspice-storage' or prefix.parent.name != 'tools' or library.parent.name != 'lib':
        raise ValueError('unsupported installation layout')
    return prefix.parent.parent


def inspect_identity(library: Path) -> IdentitySnapshot:
    identity, checks, hashes = empty_identity(), [], {}
    policy = load_inspection_policy()

    def capture(path):
        resolved = path.resolve(strict=True)
        value = dict(path=str(resolved), sha256=file_digest(resolved))
        hashes[str(path)] = value['sha256']
        return value

    def check(name, action, dependencies=()):
        if any(c.status != 'pass' for c in checks if c.id in dependencies):
            checks.append(InspectionCheck(name, True, 'not-run', 'prerequisite-failed', dependencies, ()))
            return
        try:
            action()
            checks.append(InspectionCheck(name, True, 'pass', 'verified-identity', dependencies, ()))
        except FileNotFoundError:
            checks.append(InspectionCheck(name, True, 'unavailable', 'missing-installed-file', dependencies, ()))
        except (OSError, ValueError, TypeError, KeyError, RuntimeError, NgspiceLibraryError):
            checks.append(InspectionCheck(name, True, 'fail', 'incompatible-installed-identity', dependencies, ()))

    selected = Path(library).absolute()
    check('library', lambda: identity.update(library=capture(selected)))
    if identity['library'] is None: return IdentitySnapshot(identity, tuple(checks), tuple(sorted(hashes.items())))
    library = Path(identity['library']['path'])
    root_box = []
    check('layout', lambda: root_box.append(installation_root(library)), ('library',))
    if not root_box: return IdentitySnapshot(identity, tuple(checks), tuple(sorted(hashes.items())))
    root = root_box[0]
    prefix = library.parent.parent
    record, source = {}, {}

    def build():
        for role, path in [('record',root/'toolchain-record.json'), ('lock',root/'toolchain.lock.json'), ('source',root/'toolchain/ngspice-source.json')]:
            identity[role] = capture(path)
        record.update(metadata(root/'toolchain-record.json'))
        source.update(metadata(root/'toolchain/ngspice-source.json'))
        lock = metadata(root/'toolchain.lock.json')
        if canonical(source) != canonical(policy['build']): raise ValueError('unsupported source build')
        if lock['ngspice']['commit'] != source['upstream_revision'] or lock['ngspice']['archive_sha256'] != source['source_archive_sha256']:
            raise ValueError('lock source mismatch')
        if type(record['schema_version']) is not int or record['schema_version'] != 1 or record['lock_sha256'] != identity['lock']['sha256'] or type(record['files']) is not dict:
            raise ValueError('build record mismatch')
        identity['build'] = source.copy()
        verify_recorded(root/'toolchain/ngspice-source.json')
        verify_recorded(library)

    def verify_recorded(path):
        if not path.resolve(strict=True).is_relative_to(root): raise ValueError('escaped installation')
        rel = path.relative_to(root).as_posix()
        if record['files'].get(rel) != file_digest(path): raise ValueError('record checksum mismatch')

    check('build', build, ('layout',))

    def header():
        path = prefix/'include/ngspice/sharedspice.h'
        identity['header'] = capture(path)
        verify_recorded(path)
    check('header', header, ('build',))

    def models():
        paths = sorted((library.parent/'ngspice').glob('*.cm'))
        if [p.name for p in paths] != policy['models']: raise ValueError('model inventory mismatch')
        identity['models'] = sorted((capture(p) for p in paths), key=lambda row:row['path'])
        for p in paths: verify_recorded(p)
    check('models', models, ('build',))

    for role, validator in [('storage',verify_storage_capability), ('discontinuity',verify_discontinuity_capability), ('crossing',verify_crossing_capability), ('source-cross',verify_source_cross_capability)]:
        def patch(role=role, validator=validator):
            path = Path(str(library)+'.'+role+'.json')
            metadata(path)
            identity['patches'].append(capture(path))
            verify_recorded(path)
            validator(library)
        check('patch-'+role, patch, ('build',))
    def composition_inputs():
        compiler=root/'tools/openvaf/bin/openvaf'
        fixture=Path(__file__).with_name('inspection_fixtures')/'gain.vams'
        identity['composition']=sorted((capture(compiler),capture(fixture)),key=lambda row:row['path'])
        verify_recorded(compiler)
    check('composition-inputs',composition_inputs,('build',))
    identity['patches'].sort(key=lambda row:row['path'])
    return IdentitySnapshot(identity, tuple(checks), tuple(sorted(hashes.items())))



def inspect_identity_bounded(library: Path, *, work: Path, deadline: float) -> IdentitySnapshot:
    """Bound passive reads in a child too; a FIFO or stalled filesystem cannot hang the caller."""
    import signal
    import subprocess
    import sys
    import time
    from .inspection_evidence import fields, parse_inspection_report, policy_digest, text_value, digest
    work=Path(work); work.mkdir(parents=True,exist_ok=False)
    result=work/'snapshot.json'
    process=None
    code='passive-inspection-failed'
    try:
        remaining=deadline-time.monotonic()
        if remaining<=0: raise subprocess.TimeoutExpired('identity',0)
        process=subprocess.Popen([sys.executable,'-m','amsforge.backends.ngspice.inspection_identity',
            '--library',str(Path(library).absolute()),'--output',str(result)],
            stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
        status=process.wait(timeout=remaining)
        if status: raise ValueError('passive child failed')
        value=metadata(result)
        fields(value,('identity','checks','content_hashes'))
        overall='pass' if all(c['status']=='pass' for c in value['checks'] if c['required']) else 'fail'
        report=parse_inspection_report(canonical(dict(schema_version='1.0',policy_version='1.0',
            policy_sha256=policy_digest(),status=overall,identity=value['identity'],checks=value['checks'],qualified_mappings=[])))
        hashes=[]
        if type(value['content_hashes']) is not list: raise ValueError('invalid passive hashes')
        for pair in value['content_hashes']:
            if type(pair) is not list or len(pair)!=2: raise ValueError('invalid passive hash pair')
            hashes.append((text_value(pair[0]),digest(pair[1])))
        if len({p for p,_ in hashes})!=len(hashes): raise ValueError('duplicate passive hash')
        if time.monotonic()>deadline: raise subprocess.TimeoutExpired('identity',0)
        return IdentitySnapshot(report.identity,report.checks,tuple(hashes))
    except subprocess.TimeoutExpired:
        code='inspection-deadline'
    except (OSError,ValueError,KeyError,TypeError):
        pass
    finally:
        if process is not None:
            try: os.killpg(process.pid,signal.SIGKILL)
            except ProcessLookupError: pass
            process.wait()
    return IdentitySnapshot(empty_identity(),(InspectionCheck('identity',True,'fail',code,(),()),),())


if __name__=='__main__':
    import argparse
    from dataclasses import asdict
    parser=argparse.ArgumentParser(description='Private passive identity child')
    parser.add_argument('--library',type=Path,required=True); parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    args.output.write_bytes(canonical(asdict(inspect_identity(args.library))))
