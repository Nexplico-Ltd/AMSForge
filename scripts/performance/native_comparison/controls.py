# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Exact Git package snapshots for original production Python controls."""
import importlib.metadata
from pathlib import Path, PurePosixPath
import re
import subprocess
from .contracts import record, validate
from .storage import inventory, verify_inventory, write_new


def dependencies():
    return dict(sorted((d.metadata['Name'],d.version) for d in importlib.metadata.distributions() if d.metadata['Name']))


def capture(repo: Path, before: str, after: str, destination: Path) -> dict:
    commits=(before,after)
    for commit in commits:
        if not re.fullmatch('[0-9a-f]{40}',commit):
            raise ValueError('shipping revisions require full commit IDs')
        actual=subprocess.check_output(['git','-C',str(repo),'rev-parse','--verify',commit+'^{commit}'],text=True).strip()
        if actual!=commit: raise ValueError('shipping commit mismatch')
    destination=Path(destination).absolute(); destination.mkdir()
    result={}
    for label,commit in zip(('shipping-before','shipping-after'),commits):
        package=destination/label/'src/amsforge'
        tree=subprocess.check_output(['git','-C',str(repo),'ls-tree','-rz',commit,'--','src/amsforge'])
        for entry in tree.split(b'\0'):
            if not entry: continue
            meta,name=entry.split(b'\t',1); mode,kind,blob=meta.decode().split()
            path=PurePosixPath(name.decode())
            if kind!='blob' or mode not in ('100644','100755') or '..' in path.parts or path.parts[:2]!=('src','amsforge'):
                raise ValueError('unsupported shipping package object')
            target=destination/label/str(path); target.parent.mkdir(parents=True,exist_ok=True)
            target.write_bytes(subprocess.check_output(['git','-C',str(repo),'cat-file','blob',blob]))
        if not (package/'__init__.py').is_file(): raise ValueError('shipping package missing')
        result[label]=record('control',revision=commit,repo=str(Path(repo).resolve()),package=str(package),inventory=inventory(package),dependencies=dependencies())
    write_new(destination/'controls.json',result)
    return result


def verify(control: dict) -> None:
    validate('control',control)
    if not re.fullmatch('[0-9a-f]{40}',control['revision']): raise ValueError('invalid shipping commit ID')
    verify_inventory(Path(control['package']),control['inventory'])
    try:
        expected=_git_inventory(Path(control['repo']),control['revision'])
    except (OSError,subprocess.SubprocessError) as exc:
        raise ValueError('shipping Git revision is unavailable') from exc
    if expected!=control['inventory']: raise ValueError('shipping package differs from original Git tree')
    if control['dependencies']!=dependencies(): raise ValueError('shipping dependencies changed')


def _git_inventory(repo,commit):
    import hashlib
    actual=subprocess.check_output(['git','-C',str(repo),'rev-parse','--verify',commit+'^{commit}'],text=True).strip()
    if actual!=commit: raise ValueError('shipping commit mismatch')
    tree=subprocess.check_output(['git','-C',str(repo),'ls-tree','-rz',commit,'--','src/amsforge'])
    result={}
    for entry in tree.split(b'\0'):
        if not entry: continue
        meta,name=entry.split(b'\t',1); mode,kind,blob=meta.decode().split()
        path=PurePosixPath(name.decode())
        if kind!='blob' or mode not in ('100644','100755') or path.parts[:2]!=('src','amsforge') or '..' in path.parts:
            raise ValueError('unsupported shipping Git object')
        content=subprocess.check_output(['git','-C',str(repo),'cat-file','blob',blob])
        result[PurePosixPath(*path.parts[2:]).as_posix()]=hashlib.sha256(content).hexdigest()
    if '__init__.py' not in result: raise ValueError('shipping revision has no package')
    return result
