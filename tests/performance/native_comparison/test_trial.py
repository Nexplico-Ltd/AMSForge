# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Every failed attempt remains inspectable; verification is outside measured time."""
from copy import deepcopy
import hashlib
import importlib
from pathlib import Path
import pytest
from scripts.performance.native_comparison import contracts as c, storage as s


def api():
    try: return importlib.import_module('scripts.performance.native_comparison.trial')
    except ModuleNotFoundError: pytest.fail('single-trial runner is missing')


def measurement(**changes):
    value=dict(exit_code=0,timed_out=False,cancelled=False,cleanup_verified=True,descendant_failure=False,
        wall_seconds=1.,resource_samples=4,metrics={'sampled_tree_rss_bytes':dict(value=1024,unit='bytes',availability='partial',scope='tree',method='procfs',reason='sampled')})
    for name,unit in [('tree_user_cpu_seconds','seconds'),('tree_system_cpu_seconds','seconds'),('os_voluntary_context_switches','switches'),('os_involuntary_context_switches','switches')]:
        value['metrics'][name]=dict(value=0,unit=unit,availability='partial',scope='tree',method='procfs',reason='sampled')
    value.update(changes); return value


@pytest.fixture
def setup_trial(tmp_path, frozen_inputs, monkeypatch):
    t=api()
    from scripts.performance.native_comparison import freeze, commands, oracles
    cp,ep,pp,_=frozen_inputs; path=tmp_path/'frozen.json'; freeze.freeze(cp,ep,pp,path,mode='development'); frozen=freeze.load(path)
    key=c.schedule()[0]
    monkeypatch.setattr(freeze,'verify_environment',lambda e: None)
    monkeypatch.setattr(commands,'build',lambda key,frozen,directory,supervisor_fd: (['/python','worker']+(['--supervisor-fd',str(supervisor_fd)] if supervisor_fd is not None else []),{}))
    monkeypatch.setattr(commands,'validate_output',lambda *args,**kw: {'backend':'test'})
    monkeypatch.setattr(oracles,'_scientific',lambda *args: {'status':'passed'})
    return t,key,frozen


@pytest.mark.parametrize('changes,status',[
    ({'exit_code':7},'execution_failure'),({'cancelled':True},'cancelled'),({'timed_out':True},'timeout'),
    ({'cleanup_verified':False},'supervision_failure'),({'descendant_failure':True},'supervision_failure'),
    ({'wall_seconds':float('nan')},'metric_failure'),({'wall_seconds':float('inf')},'metric_failure'),
    ({'resource_samples':0},'metric_failure')])
def test_failures_retain_attempt_and_observed_rss(tmp_path, setup_trial, monkeypatch, changes, status):
    t,key,frozen=setup_trial
    from scripts.performance import runner
    monkeypatch.setattr(runner,'execute',lambda *args,**kw: measurement(**changes))
    result=t.run_trial(key,frozen,tmp_path/'trial')
    assert result['status']==status and result['peak_rss_bytes']==1024
    stored=s.read_json(tmp_path/'trial/trial.json')
    assert stored==result and (tmp_path/'trial/measurement.json').exists()
    with pytest.raises(FileExistsError): t.run_trial(key,frozen,tmp_path/'trial')


def test_oracle_exception_preserves_seal_and_measurement(tmp_path, setup_trial, monkeypatch):
    t,key,frozen=setup_trial
    from scripts.performance import runner
    from scripts.performance.native_comparison import oracles
    def execute(argv,directory,**kw):
        result=directory/'result'; result.mkdir(); (result/'asset').write_text('sealed')
        return measurement()
    def fail(*args): raise RuntimeError('oracle failed')
    monkeypatch.setattr(runner,'execute',execute); monkeypatch.setattr(oracles,'_scientific',fail)
    result=t.run_trial(key,frozen,tmp_path/'trial')
    assert result['status']=='validation_failure' and result['wall_seconds']==1.
    assert (tmp_path/'trial/result/asset').read_text()=='sealed'
    assert result['result_inventory']==s.inventory(tmp_path/'trial/result')


def test_oracle_mutation_preserves_sealed_sizes_and_failure_record(tmp_path, setup_trial, monkeypatch):
    t,key,frozen=setup_trial
    from scripts.performance import runner
    from scripts.performance.native_comparison import oracles
    def execute(argv,directory,**kw):
        result=directory/'result'; result.mkdir(); (result/'asset').write_bytes(b'sealed')
        return measurement()
    def mutate_then_fail(case,view,output):
        source=tmp_path/'trial/result'
        (source/'asset').unlink()
        (source/'extra').write_bytes(b'changed')
        raise RuntimeError('oracle failed after mutation')
    monkeypatch.setattr(runner,'execute',execute)
    monkeypatch.setattr(oracles,'_scientific',mutate_then_fail)
    row=t.run_trial(key,frozen,tmp_path/'trial')
    assert row['status']=='validation_failure'
    assert row['result_inventory']=={'asset':hashlib.sha256(b'sealed').hexdigest()}
    assert row['result_sizes']=={'asset':len(b'sealed')}
    assert 'sealed result inventory changed' in row['error']
    assert s.read_json(tmp_path/'trial/trial.json')==row


def test_timing_excludes_oracle_and_cleanup_exception_is_retained(tmp_path, setup_trial, monkeypatch):
    t,key,frozen=setup_trial
    from scripts.performance import runner
    def fail(*args,**kw): raise runner.CleanupError('descendants alive')
    monkeypatch.setattr(runner,'execute',fail)
    row=t.run_trial(key,frozen,tmp_path/'trial')
    assert row['status']=='supervision_failure' and 'descendants alive' in row['error']
    assert s.read_json(tmp_path/'trial/trial.json')==row


@pytest.mark.parametrize('boundary',['worker','cli'])
def test_validation_time_is_not_added_to_measured_boundary(tmp_path, setup_trial, monkeypatch,boundary):
    t,key,frozen=setup_trial
    from scripts.performance import runner
    from scripts.performance.native_comparison import oracles
    import time
    key=next(r for r in c.schedule() if r['case_index']==0 and r['boundary']==boundary)
    def execute(argv,directory,**kw):
        result=directory/'result'; result.mkdir(); (result/'asset').write_text('sealed')
        assert kw['timeout']==(90 if boundary=='worker' else 120)
        return measurement(wall_seconds=.001)
    def slow(*args): time.sleep(.02); return {'status':'passed'}
    monkeypatch.setattr(runner,'execute',execute); monkeypatch.setattr(oracles,'_scientific',slow)
    row=t.run_trial(key,frozen,tmp_path/'trial')
    assert row['status']=='success' and row['wall_seconds']==.001


def test_successful_trial_seals_summary_then_removes_large_outputs(tmp_path, setup_trial, monkeypatch):
    t,key,frozen=setup_trial
    from scripts.performance import runner
    from scripts.performance.native_comparison import oracles
    from scripts.performance.native_comparison import trial as trial_module
    original_rmtree=trial_module.shutil.rmtree
    receipt_preceded_deletion=[]
    def check_receipt_first(path,*args,**kwargs):
        if Path(path).name=='result':
            receipt=s.read_json(Path(path).parent/'compact-evidence.json')
            assert receipt['summary']['result_inventory']=={'asset':hashlib.sha256(b'large scientific payload').hexdigest()}
            assert receipt['summary']['oracle']['status']=='passed'
            receipt_preceded_deletion.append(True)
        return original_rmtree(path,*args,**kwargs)
    monkeypatch.setattr(trial_module.shutil,'rmtree',check_receipt_first)
    def execute(argv,directory,**kw):
        result=directory/'result'; result.mkdir()
        (result/'asset').write_bytes(b'large scientific payload')
        return measurement(wall_seconds=.001)
    monkeypatch.setattr(runner,'execute',execute)
    monkeypatch.setattr(oracles,'_scientific',lambda *args: {'status':'passed'})
    row=t.run_trial(key,frozen,tmp_path/'trial')
    assert row['status']=='success'
    assert row['raw_outputs_retained'] is False
    assert row['result_inventory']=={'asset':hashlib.sha256(b'large scientific payload').hexdigest()}
    assert row['result_sizes']=={'asset':len(b'large scientific payload')}
    assert receipt_preceded_deletion==[True]
    assert not (tmp_path/'trial/result').exists()
    assert not (tmp_path/'trial/verification').exists()
    assert (tmp_path/'trial/measurement.json').is_file()


def test_compact_receipt_write_failure_keeps_validated_output(tmp_path, setup_trial, monkeypatch):
    t,key,frozen=setup_trial
    from scripts.performance import runner
    real_write=s.write_new
    def execute(argv,directory,**kw):
        result=directory/'result'; result.mkdir(); (result/'asset').write_bytes(b'keep until receipt is durable')
        return measurement(wall_seconds=.001)
    def fail_receipt(path,value):
        if Path(path).name=='compact-evidence.json': raise OSError('receipt storage failed')
        return real_write(path,value)
    monkeypatch.setattr(runner,'execute',execute)
    monkeypatch.setattr(s,'write_new',fail_receipt)
    row=t.run_trial(key,frozen,tmp_path/'trial')
    assert row['status']=='validation_failure'
    assert row['raw_outputs_retained'] is True
    assert (tmp_path/'trial/result/asset').read_bytes()==b'keep until receipt is durable'


def test_direct_trial_rejects_unapproved_official_promotion(tmp_path, setup_trial, monkeypatch):
    t,key,frozen=setup_trial
    from scripts.performance import runner
    frozen['mode']='official'; frozen['manifest_sha256']=s.digest({k:v for k,v in frozen.items() if k!='manifest_sha256'})
    def refuse(*args,**kw): pytest.fail('official process must not launch')
    monkeypatch.setattr(runner,'execute',refuse)
    row=t.run_trial(key,frozen,tmp_path/'trial')
    assert row['status']=='identity_failure' and 'prerequisite' in row['error']
