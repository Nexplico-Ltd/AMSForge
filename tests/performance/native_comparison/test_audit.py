# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Audit never qualifies missing cells or trusts a producer's success flag."""
import importlib
import pytest
from scripts.performance.native_comparison import storage as s, contracts as c


def api():
    try: return importlib.import_module('scripts.performance.native_comparison.audit')
    except ModuleNotFoundError: pytest.fail('independent audit is missing')


def test_missing_cells_have_no_qualifying_median(tmp_path,frozen_inputs):
    a=api()
    from scripts.performance.native_comparison import freeze
    cp,ep,pp,_=frozen_inputs; path=tmp_path/'frozen.json'; freeze.freeze(cp,ep,pp,path,mode='development')
    result=a.audit(path,tmp_path/'absent',tmp_path/'audit.json')
    assert result['counts']['missing']==1920
    assert result['performance_accepted'] is False
    assert all(cell['median_wall_seconds'] is None and not cell['complete'] for cell in result['cells'])


@pytest.mark.parametrize('ratio,dense,boundary,passed',[(1.05,False,'worker',True),(1.0501,False,'worker',False),
    (.8,True,'worker',True),(.8001,True,'worker',False),(1.05,True,'cli',True)])
def test_exact_wall_thresholds(ratio,dense,boundary,passed):
    a=api()
    result=a.compare(dict(complete=True,median_wall_seconds=ratio,median_rss_bytes=100),
                     dict(complete=True,median_wall_seconds=1.,median_rss_bytes=100),dense=dense,boundary=boundary)
    assert result['passed'] is passed


def test_rss_absolute_allowance_and_shipping_reference():
    a=api(); base=dict(complete=True,median_wall_seconds=1.,median_rss_bytes=100)
    candidate=dict(complete=True,median_wall_seconds=1.,median_rss_bytes=4194404)
    assert a.compare(candidate,base,dense=False,boundary='cli')['passed']
    candidate['median_rss_bytes']+=1
    assert not a.compare(candidate,base,dense=False,boundary='cli')['passed']


def test_interrupted_start_and_truncated_journal_cannot_qualify(tmp_path,frozen_inputs):
    a=api()
    from scripts.performance.native_comparison import freeze
    cp,ep,pp,_=frozen_inputs; path=tmp_path/'frozen.json'; freeze.freeze(cp,ep,pp,path,mode='development'); f=freeze.load(path)
    run=tmp_path/'runs/docker'; run.mkdir(parents=True)
    (run/'journal.ndjson').write_bytes(s.canonical(c.record('start',trial_id=c.schedule()[0]['trial_id'],frozen_sha256=f['manifest_sha256']))+b'\n{"kind":')
    report=a.audit(path,tmp_path/'runs',tmp_path/'audit.json')
    assert report['counts']['interrupted']==1
    assert not report['performance_accepted'] and report['issues']


def test_duplicate_or_off_schedule_trial_is_rejected(tmp_path,frozen_inputs):
    a=api()
    from scripts.performance.native_comparison import freeze
    cp,ep,pp,_=frozen_inputs; path=tmp_path/'frozen.json'; freeze.freeze(cp,ep,pp,path,mode='development'); f=freeze.load(path)
    run=tmp_path/'runs/docker'; run.mkdir(parents=True)
    start=c.record('start',trial_id=c.schedule()[0]['trial_id'],frozen_sha256=f['manifest_sha256'])
    (run/'journal.ndjson').write_bytes((s.canonical(start)+b'\n')*2)
    with pytest.raises(ValueError,match='journal'): a.audit(path,tmp_path/'runs',tmp_path/'audit.json')


@pytest.mark.parametrize('damage',['raw_failure','changed_science','forged_receipt'])
def test_rehashed_producer_success_cannot_hide_bad_evidence(tmp_path,setup_trial,monkeypatch,damage):
    a=api(); t,key,frozen=setup_trial
    from scripts.performance import runner
    from scripts.performance.native_comparison import oracles
    from tests.performance.native_comparison.test_trial import measurement
    def execute(argv,directory,**kw):
        result=directory/'result'; result.mkdir(); (result/'asset').write_text('sealed'); return measurement()
    monkeypatch.setattr(runner,'execute',execute)
    root=tmp_path/'runs/docker'; root.mkdir(parents=True)
    directory=root/key['trial_id']; row=t.run_trial(key,frozen,directory)
    if damage=='raw_failure':
        raw=s.read_json(directory/'measurement.json'); raw['exit_code']=9
        (directory/'measurement.json').write_bytes(s.canonical(raw))
    elif damage=='changed_science':
        row['oracle']['scientific_files']['asset']='f'*64
    else:
        receipt=s.read_json(directory/'compact-evidence.json'); receipt['result_bytes']+=1
        (directory/'compact-evidence.json').write_bytes(s.canonical(receipt))
    row['evidence_inventory']=t.evidence_inventory(directory)
    (directory/'trial.json').write_bytes(s.canonical(row))
    start=c.record('start',trial_id=key['trial_id'],frozen_sha256=frozen['manifest_sha256'])
    finish=c.record('finish',trial_id=key['trial_id'],record_sha256=s.file_digest(directory/'trial.json'))
    (root/'journal.ndjson').write_bytes(s.canonical(start)+b'\n'+s.canonical(finish)+b'\n')
    path=tmp_path/'audit-frozen.json'; s.write_new(path,frozen)
    report=a.audit(path,tmp_path/'runs',tmp_path/'audit.json')
    assert report['counts']['validation_failure']==1 and not report['performance_accepted']
    expected={'raw_failure':'unsafe raw','changed_science':'compact evidence','forged_receipt':'compact evidence receipt digest'}[damage]
    assert expected in report['issues'][0]['reason']


from tests.performance.native_comparison.test_trial import setup_trial


def test_audit_accepts_compacted_trial_without_restoring_simulation_tree(tmp_path,setup_trial,monkeypatch):
    a=api(); t,key,frozen=setup_trial
    from scripts.performance import runner
    from tests.performance.native_comparison.test_trial import measurement
    def execute(argv,directory,**kw):
        result=directory/'result'; result.mkdir(); (result/'asset').write_bytes(b'validated payload')
        return measurement()
    monkeypatch.setattr(runner,'execute',execute)
    root=tmp_path/'runs/docker'; root.mkdir(parents=True)
    directory=root/key['trial_id']; row=t.run_trial(key,frozen,directory)
    assert row['status']=='success' and not (directory/'result').exists()
    start=c.record('start',trial_id=key['trial_id'],frozen_sha256=frozen['manifest_sha256'])
    finish=c.record('finish',trial_id=key['trial_id'],record_sha256=s.file_digest(directory/'trial.json'))
    (root/'journal.ndjson').write_bytes(s.canonical(start)+b'\n'+s.canonical(finish)+b'\n')
    path=tmp_path/'frozen-audit.json'; s.write_new(path,frozen)
    report=a.audit(path,tmp_path/'runs',tmp_path/'audit.json')
    assert report['counts']['success']==1 and report['counts'].get('validation_failure',0)==0
    assert report['retained_data_policy']['raw_result_replay_available'] is False
