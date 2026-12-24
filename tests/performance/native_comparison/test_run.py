# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Schedules cannot resume or overlap, and interruptions retain started keys."""
import importlib
import pytest
from scripts.performance.native_comparison import storage as s, contracts as c


def api():
    try: return importlib.import_module('scripts.performance.native_comparison.run')
    except ModuleNotFoundError: pytest.fail('sequential runner is missing')


@pytest.fixture
def setup_run(tmp_path, frozen_inputs, monkeypatch):
    r=api()
    from scripts.performance.native_comparison import freeze
    cp,ep,pp,_=frozen_inputs; path=tmp_path/'frozen.json'; freeze.freeze(cp,ep,pp,path,mode='development')
    monkeypatch.setattr(freeze,'verify_environment',lambda e:None)
    return r,path


def test_runner_uses_exact_960_launcher_rows(tmp_path, setup_run, monkeypatch):
    r,path=setup_run; seen=[]
    def trial(key,frozen,directory):
        directory.mkdir(); row={'status':'success','key':key}; s.write_new(directory/'trial.json',row); seen.append(key); return row
    monkeypatch.setattr(r,'run_trial',trial)
    assert r.run(path,tmp_path/'runs',launcher='docker')==0
    assert seen==c.schedule()[:960]
    assert len((tmp_path/'runs/docker/journal.ndjson').read_text().splitlines())==1920
    with pytest.raises(FileExistsError): r.run(path,tmp_path/'runs',launcher='docker')


def test_cancel_stops_before_next_launch(tmp_path, setup_run, monkeypatch):
    r,path=setup_run
    def trial(key,frozen,directory):
        directory.mkdir(); row={'status':'cancelled','key':key}; s.write_new(directory/'trial.json',row); return row
    monkeypatch.setattr(r,'run_trial',trial)
    assert r.run(path,tmp_path/'runs',launcher='docker')==1
    assert len((tmp_path/'runs/docker/journal.ndjson').read_text().splitlines())==2
    assert s.read_json(tmp_path/'runs/docker/stop.json')['reason']=='cancelled'


def test_crash_after_result_before_finish_does_not_retry(tmp_path, setup_run, monkeypatch):
    r,path=setup_run
    def trial(key,frozen,directory):
        directory.mkdir(); s.write_new(directory/'trial.json',{'status':'interrupted'}); raise RuntimeError('crash')
    monkeypatch.setattr(r,'run_trial',trial)
    assert r.run(path,tmp_path/'runs',launcher='docker')==1
    assert len((tmp_path/'runs/docker/journal.ndjson').read_text().splitlines())==1
    with pytest.raises(FileExistsError): r.run(path,tmp_path/'runs',launcher='docker')


def test_shared_launcher_lock_refuses_overlap(tmp_path, setup_run):
    r,path=setup_run
    import fcntl
    root=tmp_path/'runs'; root.mkdir()
    with (root/'launcher.lock').open('a') as stream:
        fcntl.flock(stream,fcntl.LOCK_EX|fcntl.LOCK_NB)
        with pytest.raises(ValueError,match='active'): r.run(path,root,launcher='podman')
    assert not (root/'podman').exists()
