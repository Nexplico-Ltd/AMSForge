# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Missing physical gates and modified identities must block official timing."""
from copy import deepcopy
import importlib
import pytest
from scripts.performance.native_comparison import storage as s


def api():
    try: return importlib.import_module('scripts.performance.native_comparison.freeze')
    except ModuleNotFoundError: pytest.fail('full comparison freeze is missing')


def test_official_freeze_requires_both_launcher_physical_gates(tmp_path):
    f=api()
    with pytest.raises(ValueError,match='prerequisite'): f.validate_prerequisites({'stages':[]},{'build':{},'images':{}},official=True)


def test_unrelated_revision_pass_cannot_authorize_freeze(tmp_path):
    f=api(); execution={'build':{'source':'a'},'images':{'docker':'b','podman':'c'}}
    stages=[dict(stage=name,status='passed',build={'source':'wrong'},images=execution['images'],evidence=[]) for name in f.STAGES]
    with pytest.raises(ValueError): f.validate_prerequisites({'stages':stages},execution,official=True)


def test_development_freeze_is_immutable_and_binds_1920_rows(tmp_path, frozen_inputs):
    cp,ep,pp,execution=frozen_inputs; f=api(); out=tmp_path/'freeze.json'
    f.freeze(cp,ep,pp,out,mode='development')
    value=f.load(out)
    assert value['mode']=='development' and len(value['schedule'])==1920
    with pytest.raises(FileExistsError): f.freeze(cp,ep,pp,out,mode='development')
    value['schedule'].pop(); value['manifest_sha256']=s.digest({k:v for k,v in value.items() if k!='manifest_sha256'})
    bad=tmp_path/'bad.json'; s.write_new(bad,value)
    with pytest.raises(ValueError,match='schedule'): f.load(bad)


def test_development_manifest_never_becomes_official(tmp_path, frozen_inputs):
    cp,ep,pp,_=frozen_inputs; f=api(); out=tmp_path/'freeze.json'
    f.freeze(cp,ep,pp,out,mode='development'); value=s.read_json(out); value['mode']='official'
    value['manifest_sha256']=s.digest({k:v for k,v in value.items() if k!='manifest_sha256'})
    bad=tmp_path/'bad.json'; s.write_new(bad,value)
    with pytest.raises(ValueError,match='prerequisite'): f.load(bad)


def test_modified_input_is_rejected_even_with_rehashed_manifest(tmp_path, frozen_inputs):
    cp,ep,pp,_=frozen_inputs; f=api(); out=tmp_path/'freeze.json'; f.freeze(cp,ep,pp,out,mode='development')
    (tmp_path/'inputs/asset').write_text('changed')
    with pytest.raises(ValueError,match='inventory'): f.load(out)


def test_source_mutation_is_rejected_on_load(tmp_path, frozen_inputs, monkeypatch):
    cp,ep,pp,_=frozen_inputs; f=api(); code=tmp_path/'repo'; (code/'src').mkdir(parents=True)
    source=code/'src/program.py'; source.write_text('value=1\n')
    monkeypatch.setattr(f,'ROOT',code)
    out=tmp_path/'freeze.json'; f.freeze(cp,ep,pp,out,mode='development')
    source.write_text('value=2\n')
    with pytest.raises(ValueError,match='source'): f.load(out)


def test_added_source_file_is_rejected_on_load(tmp_path,frozen_inputs,monkeypatch):
    cp,ep,pp,_=frozen_inputs; f=api(); code=tmp_path/'repo'; (code/'src').mkdir(parents=True)
    (code/'src/program.py').write_text('value=1\n'); monkeypatch.setattr(f,'ROOT',code)
    out=tmp_path/'freeze.json'; f.freeze(cp,ep,pp,out,mode='development')
    (code/'src/override.py').write_text('value=2\n')
    with pytest.raises(ValueError,match='source'): f.load(out)


def test_podman_runtime_marker_does_not_change_child_execution_environment(monkeypatch):
    f=api(); execution={'environment':{'OMP_NUM_THREADS':'1'}}
    monkeypatch.setattr(f.os,'environ',{'OMP_NUM_THREADS':'1','container':'podman'})
    monkeypatch.setattr(f,'verify_execution',lambda environment: None)
    f.verify_environment(execution)


def test_unbound_ambient_environment_still_blocks_trial(monkeypatch):
    f=api(); execution={'environment':{'OMP_NUM_THREADS':'1'}}
    monkeypatch.setattr(f.os,'environ',{'OMP_NUM_THREADS':'1','UNBOUND_SETTING':'unexpected'})
    with pytest.raises(ValueError,match='ambient execution environment changed'):
        f.verify_environment(execution)
