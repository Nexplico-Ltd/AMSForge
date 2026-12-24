# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import pytest
from amsforge.backends.ngspice import inspection as module
from amsforge.backends.ngspice.inspection_evidence import ProbeOutcome, canonical, load_inspection_policy
from tests.backend.test_inspection_identity import make_installation
from tests.backend.inspection_helpers import payload


@pytest.fixture
def installed(tmp_path,monkeypatch):
    lib=make_installation(tmp_path/'root')
    def probe(name,library,work,**options):
        work.mkdir(parents=True)
        value=payload(name,library,work)
        (work/'result.json').write_bytes(canonical(value))
        return ProbeOutcome(name,'pass','observed',tuple(p.name for p in sorted(work.iterdir())))
    monkeypatch.setattr(module,'run_inspection_probe',probe)
    return lib


def test_repeated_reports_match(installed,tmp_path):
    first=module.inspect_ngspice(installed,tmp_path/'one')
    second=module.inspect_ngspice(installed,tmp_path/'two')
    assert first.status==second.status=='pass'
    assert (tmp_path/'one/report.json').read_bytes()==(tmp_path/'two/report.json').read_bytes()
    for c in first.checks:
        for name,digest in c.evidence:
            assert hashlib.sha256((tmp_path/'one'/name).read_bytes()).hexdigest()==digest


def test_changed_identity_during_probing_fails(installed,tmp_path,monkeypatch):
    original=module.inspect_identity; calls=[]
    def identity(lib,**kwargs):
        snapshot=original(lib,**kwargs); calls.append(1)
        return replace(snapshot,content_hashes=()) if len(calls)>1 else snapshot
    monkeypatch.setattr(module,'inspect_identity',identity)
    assert module.inspect_ngspice(installed,tmp_path/'out').status=='fail'


def test_missing_prerequisite_does_not_launch(tmp_path,monkeypatch):
    monkeypatch.setattr(module,'run_inspection_probe',lambda *a,**k:pytest.fail('launched'))
    report=module.inspect_ngspice(tmp_path/'missing',tmp_path/'out')
    assert report.status=='fail'
    assert any(c.status=='not-run' for c in report.checks)


@pytest.mark.parametrize('mode',['exists','symlink','race','failure','interrupt'])
def test_no_partial_or_overwritten_destination(installed,tmp_path,monkeypatch,mode):
    out=tmp_path/'out'
    if mode=='exists': out.mkdir(); (out/'owner').write_text('keep')
    elif mode=='symlink': out.symlink_to(tmp_path/'missing')
    else:
        def publish(stage,destination):
            if mode=='race': destination.mkdir(); (destination/'owner').write_text('keep')
            if mode=='interrupt': raise KeyboardInterrupt()
            raise OSError('cannot publish')
        monkeypatch.setattr(module,'_publish_new_directory',publish)
    with pytest.raises((OSError,KeyboardInterrupt)): module.inspect_ngspice(installed,out)
    if mode in ('exists','race'): assert (out/'owner').read_text()=='keep'
    elif mode=='symlink': assert out.is_symlink()
    else: assert not out.exists()
    assert not list(tmp_path.glob('.out.amsforge-*'))


def test_failed_probe_does_not_hide_independent_checks(installed,tmp_path,monkeypatch):
    original=module.run_inspection_probe; called=[]
    def probe(name,*args,**kw):
        called.append(name); value=original(name,*args,**kw)
        return replace(value,status='fail',code='crashed') if name=='dac' else value
    monkeypatch.setattr(module,'run_inspection_probe',probe)
    report=module.inspect_ngspice(installed,tmp_path/'out')
    assert report.status=='fail' and 'lifecycle' in called
    assert (tmp_path/'out/report.json').is_file()
