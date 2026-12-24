#!/usr/bin/env python3
# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Index and independently audit retained installed M8.1 qualification bundles."""
import argparse
from dataclasses import asdict
from pathlib import Path
import re
import hashlib
import zipfile
from amsforge.backends.ngspice.inspection_evidence import (canonical,digest,fields,
    load_inspection_policy,parse_inspection_report,policy_digest,read_json,relative_file)
from amsforge.backends.ngspice.inspection_identity import file_digest


def verify_acceptance(root):
    root=Path(root).resolve(strict=True)
    index=read_json((root/'acceptance.json').read_bytes())
    fields(index,('schema_version','source_revision','wheel_sha256','images','evidence'))
    if index['schema_version']!='1.0' or re.fullmatch('[0-9a-f]{40}',str(index['source_revision'])) is None:
        raise ValueError('invalid acceptance identity')
    digest(index['wheel_sha256']); fields(index['images'],('docker','podman'))
    if type(index['evidence']) is not dict: raise ValueError('invalid evidence inventory')
    for name,expected in index['evidence'].items():
        relative_file(name); digest(expected); path=root/name
        if path.is_symlink() or not path.resolve().is_relative_to(root) or file_digest(path)!=expected:
            raise ValueError('acceptance evidence digest mismatch')
    actual={p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file() and p!=root/'acceptance.json'}
    if actual!=set(index['evidence']): raise ValueError('acceptance evidence inventory mismatch')
    for launcher,image in index['images'].items():
        if re.fullmatch('sha256:[0-9a-f]{64}',str(image)) is None: raise ValueError('invalid image ID')
        base=root/launcher
        wheels=list((base/'wheels').glob('*.whl'))
        if len(wheels)!=1 or file_digest(wheels[0])!=index['wheel_sha256']:
            raise ValueError('retained wheel digest mismatch')
        identity=read_json((base/'identity.json').read_bytes())
        if identity!=dict(image=image,source_revision=index['source_revision'],wheel_sha256=index['wheel_sha256']):
            raise ValueError('gate identity mismatch')
        gate=read_json((base/'gate.json').read_bytes())
        if gate.get('status')!='pass' or gate.get('wheel_sha256')!=index['wheel_sha256'] or gate.get('exit_codes')!=dict(first=0,second=0,**{'corrupt-model':1,'corrupt-sidecar':1}):
            raise ValueError('gate did not pass all required cases')
        with zipfile.ZipFile(wheels[0]) as archive:
            if hashlib.sha256(archive.read('amsforge/__init__.py')).hexdigest()!=gate['package']['sha256']:
                raise ValueError('installed package digest differs from wheel')
            if canonical(read_json(archive.read('amsforge/backends/ngspice/inspection_policy.json')))!=canonical(load_inspection_policy()):
                raise ValueError('wheel policy differs from inspection policy')
            fixture_sha=hashlib.sha256(archive.read('amsforge/backends/ngspice/inspection_fixtures/gain.vams')).hexdigest()
        if not gate['package']['path'].startswith('/tmp/m81-installed/amsforge/') or gate['package']['policy'] is not True or gate['package']['fixture'] is not True:
            raise ValueError('installed provenance mismatch')
        if (base/'first/report.json').read_bytes()!=(base/'second/report.json').read_bytes(): raise ValueError('repeated report mismatch')
        for name in ('first','second','corrupt-model','corrupt-sidecar'):
            report=parse_inspection_report((base/name/'report.json').read_bytes())
            if report.policy_sha256!=policy_digest(): raise ValueError('inspection policy mismatch')
            if report.status!=('pass' if name in ('first','second') else 'fail'): raise ValueError('inspection outcome mismatch')
            if name in ('first','second'):
                from amsforge.backends.ngspice.inspection_process import validate_result
                from amsforge.backends.ngspice.inspection_observations import validate_consumed_inputs
                for probe_id in load_inspection_policy()['probes']:
                    work=base/name/'probes'/probe_id
                    raw=validate_result((work/'result.json').read_bytes(),probe_id)
                    if raw['status']!='pass': raise ValueError('physical probe did not pass')
                    generated=file_digest(work/'model.osdi') if probe_id=='osdi-composition' else None
                    validate_consumed_inputs(raw,report.identity,generated)
                if not any(Path(row['path']).name=='gain.vams' and row['sha256']==fixture_sha for row in report.identity['composition']):
                    raise ValueError('composition fixture differs from wheel')
                expected={'probe-'+p for p in load_inspection_policy()['probes']}|{'fresh-process-repeat','unchanged-identity','inspection-deadline'}
                if not expected<={c.id for c in report.checks if c.status=='pass'}: raise ValueError('incomplete physical probe matrix')
            for check in report.checks:
                for file,sha in check.evidence:
                    if file_digest(base/name/relative_file(file))!=sha: raise ValueError('inspection artifact digest mismatch')
    return index


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify',type=Path)
    parser.add_argument('--output-dir',type=Path)
    parser.add_argument('--source-revision'); parser.add_argument('--wheel-sha256')
    parser.add_argument('--docker-image'); parser.add_argument('--podman-image')
    args=parser.parse_args()
    if args.verify:
        verify_acceptance(args.verify); print('M8.1 acceptance evidence verified'); return 0
    if any(v is None for v in (args.output_dir,args.source_revision,args.wheel_sha256,args.docker_image,args.podman_image)):
        parser.error('indexing requires output directory, source revision, wheel digest and both immutable images')
    root=args.output_dir
    evidence={p.relative_to(root).as_posix():file_digest(p) for p in sorted(root.rglob('*')) if p.is_file() and p.name!='acceptance.json'}
    index=dict(schema_version='1.0',source_revision=args.source_revision,wheel_sha256=args.wheel_sha256,images=dict(docker=args.docker_image,podman=args.podman_image),evidence=evidence)
    target=root/'acceptance.json'
    with target.open('xb') as stream: stream.write(canonical(index))
    try: verify_acceptance(root)
    except BaseException:
        target.unlink(); raise
    print('M8.1 acceptance evidence indexed and verified')
    return 0


if __name__=='__main__': raise SystemExit(main())
