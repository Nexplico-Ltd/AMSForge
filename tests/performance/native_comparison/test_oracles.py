# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Verification errors must preserve original scientific evidence."""
import importlib
import time
import pytest
from scripts.performance.native_comparison.storage import inventory


def api():
    try: return importlib.import_module('scripts.performance.native_comparison.oracles')
    except ModuleNotFoundError: pytest.fail('independent oracles are missing')


def inputs(tmp_path):
    result=tmp_path/'result'; result.mkdir(); (result/'data').write_text('sealed')
    return {'family':'rc','scientific_files':['data'],'parameters':{},'id':'test'},result


def test_oracle_writes_copy_then_raises(tmp_path, monkeypatch):
    c,result=inputs(tmp_path); original=inventory(result); o=api()
    def fail(case,view,out):
        assert (view/'data').stat().st_ino!=(result/'data').stat().st_ino
        (view/'data').write_text('derived')
        raise RuntimeError('real oracle exception')
    monkeypatch.setattr(o,'_scientific',fail)
    with pytest.raises(RuntimeError,match='real oracle exception'): o.verify(c,result,tmp_path/'verify',seconds=1)
    assert inventory(result)==original
    assert (tmp_path/'verify/failure.json').exists()


def test_original_mutation_is_detected_even_on_exception(tmp_path, monkeypatch):
    c,result=inputs(tmp_path); o=api()
    def fail(case,view,out):
        (result/'data').write_text('mutation')
        raise RuntimeError('oracle crashed')
    monkeypatch.setattr(o,'_scientific',fail)
    with pytest.raises(ValueError,match='inventory changed'): o.verify(c,result,tmp_path/'verify',seconds=1)


def test_validation_timeout_preserves_sealed_output(tmp_path, monkeypatch):
    c,result=inputs(tmp_path); original=inventory(result); o=api()
    def slow(*args): time.sleep(.1)
    monkeypatch.setattr(o,'_scientific',slow)
    with pytest.raises(TimeoutError): o.verify(c,result,tmp_path/'verify',seconds=.01)
    assert inventory(result)==original


def test_real_source_cross_oracle_rejects_changed_scientific_records(tmp_path):
    o=api(); result=tmp_path/'result'; result.mkdir()
    (result/'source-cross-notifications.ndjson').write_text('{"time":{"numerator":0,"denominator":1}}\n')
    with pytest.raises(ValueError,match='roots'): o._cross({'parameters':{'variant':'cross-only'}},result)


def test_scientific_json_is_canonical_but_recording_bytes_are_exact(tmp_path,monkeypatch):
    o=api(); monkeypatch.setattr(o,'_scientific',lambda *args:{'status':'passed'})
    reports=[]
    for index,(text,recording) in enumerate([
        ('{\n "value": 1, "time": 0.0\n}\n',b'recording-one'),
        ('{"time":0.0,"value":1}\n',b'recording-one'),
        ('{"time":0.0,"value":2}\n',b'recording-one'),
        ('{"time":0.0,"value":1}\n',b'recording-two'),
    ]):
        result=tmp_path/str(index); result.mkdir()
        (result/'source-cross-baseline.json').write_text(text)
        (result/'probe-observations.ndjson.gz').write_bytes(recording)
        before=inventory(result)
        case=dict(id='test',scientific_files=list(before))
        reports.append(o.verify(case,result,tmp_path/('view-'+str(index)),seconds=1)['scientific_files'])
        assert inventory(result)==before
    assert reports[0]==reports[1]
    assert reports[1]!=reports[2]
    assert reports[1]!=reports[3]
