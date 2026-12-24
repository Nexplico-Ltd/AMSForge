# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Physical smoke traverses every production route without official timing."""
import importlib
import pytest
from scripts.performance.native_comparison import contracts as c, storage as s


def api():
    try: return importlib.import_module('tests.integration.native_comparison_v2_containers')
    except ModuleNotFoundError: pytest.fail('v2 physical helper is missing')


def test_smoke_runs_all_required_routes(tmp_path,monkeypatch):
    h=api(); seen=[]
    frozen={'mode':'development','schedule':c.schedule()}
    monkeypatch.setattr(h.freeze,'load',lambda path:frozen)
    def trial(key,record,directory): seen.append(key); return {'status':'success','oracle':{'scientific_files':{'asset':'a'*64}}}
    monkeypatch.setattr(h,'run_trial',trial)
    report=h.inside(tmp_path/'frozen',tmp_path/'out','docker')
    assert report['attempts']==160 and report['failures']==0
    assert len({(r['case_id'],r['arm'],r['boundary']) for r in seen})==160
    assert {r['repeat'] for r in seen}=={0}
    assert report['performance_accepted'] is False


def test_smoke_requires_explicit_config_and_rejects_official(tmp_path,monkeypatch):
    h=api(); monkeypatch.delenv('AMSFORGE_NATIVE_COMPARISON_V2_CONFIG',raising=False)
    with pytest.raises(h.MissingPrerequisites): h.run_smoke('docker',tmp_path/'out')
    monkeypatch.setattr(h.freeze,'load',lambda path:{'mode':'official'})
    with pytest.raises(ValueError,match='development'): h.inside(tmp_path/'frozen',tmp_path/'out','docker')


@pytest.mark.parametrize('launcher,inspected',[('docker','sha256:'+'a'*64),('podman','a'*64)])
def test_smoke_accepts_exact_launcher_digest_formats(tmp_path,monkeypatch,launcher,inspected):
    import subprocess
    h=api()
    image='sha256:'+'a'*64
    config=tmp_path/'config.json'
    s.write_new(config,{name:dict(image=image,frozen='/inputs/frozen.json',mounts=[]) for name in c.LAUNCHERS})
    monkeypatch.setenv('AMSFORGE_NATIVE_COMPARISON_V2_CONFIG',str(config))
    output=tmp_path/'output'
    report=dict(mode='development',performance_accepted=False,attempts=160,failures=0)
    def execute(argv,**kwargs):
        if argv[1:3]==['image','inspect']:
            return subprocess.CompletedProcess(argv,0,stdout=inspected+'\n')
        assert argv[1]=='run' and image in argv
        (output/'trials').mkdir()
        s.write_new(output/'trials/smoke.json',report)
        return subprocess.CompletedProcess(argv,0)
    monkeypatch.setattr(h.subprocess,'run',execute)
    assert h.run_smoke(launcher,output)==report


@pytest.mark.parametrize('inspected',['b'*64,'a'*12,'sha256:'+'b'*64])
def test_smoke_rejects_different_or_short_inspected_digest(tmp_path,monkeypatch,inspected):
    import subprocess
    h=api(); image='sha256:'+'a'*64
    config=tmp_path/'config.json'
    s.write_new(config,{name:dict(image=image,frozen='/inputs/frozen.json',mounts=[]) for name in c.LAUNCHERS})
    monkeypatch.setenv('AMSFORGE_NATIVE_COMPARISON_V2_CONFIG',str(config))
    monkeypatch.setattr(h.subprocess,'run',lambda argv,**kwargs:subprocess.CompletedProcess(argv,0,stdout=inspected+'\n'))
    with pytest.raises(ValueError,match='actual image identity differs'):
        h.run_smoke('podman',tmp_path/'output')
