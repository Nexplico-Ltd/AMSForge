# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Captured metadata cannot change the meaning or deadline of the actual job."""
from copy import deepcopy
import importlib
import subprocess
import pytest
from scripts.performance.native_comparison.contracts import case_definitions


def api():
    try: return importlib.import_module('scripts.performance.native_comparison.capture')
    except ModuleNotFoundError: pytest.fail('full input capture is missing')


def test_deadline_metadata_cannot_override_decoded_job(tmp_path):
    c=api(); case=c.prepare_case(case_definitions()[3],tmp_path/'case')
    c.validate_case(case)
    assert case['production_seconds']==90
    for field,value in [('production_seconds',1800),('until_tick',20),('parameters',{'horizon':10,'delay':10,'probes':0})]:
        bad=deepcopy(case); bad[field]=value
        with pytest.raises(ValueError): c.validate_case(bad)


def test_capture_rejects_changed_external_inputs_before_publication(tmp_path):
    c=api()
    with pytest.raises(ValueError, match='CP-PLL'):
        c.capture(tmp_path/'output',repo=tmp_path,cp_pll_sources=tmp_path/'absent',before='a'*40,after='b'*40)
    assert not (tmp_path/'output').exists()


def test_nonexternal_cases_require_no_simulator(tmp_path, monkeypatch):
    c=api()
    # Loading the solver is forbidden; preparation may invoke static probe commands.
    monkeypatch.setattr('ctypes.CDLL',lambda *a,**kw: (_ for _ in ()).throw(AssertionError('solver loaded')))
    cases=[c.prepare_case(d,tmp_path/d['id']) for d in case_definitions()[:-1]]
    assert len(cases)==15
    for case in cases: c.validate_case(case)
    assert cases[-1]['until_tick']==4096000000 and cases[-1]['production_seconds']==1800


def test_capture_has_all_16_exact_cases(tmp_path):
    c=api()
    from tests.cp_pll_workspace import sources_for_tests
    sources=sources_for_tests()
    cases=[c.prepare_case(d,tmp_path/d['id'],cp_pll_sources=sources) for d in case_definitions()]
    for case in cases: c.validate_case(case)
    assert len(cases)==16
    cp=cases[-1]
    assert cp['until_tick']==40000000000 and cp['production_seconds']==1800
    assert cp['rss_cap_bytes']==536870912
    assert cp['max_step_seconds']=={'numerator':1,'denominator':100000000000}


@pytest.mark.parametrize('field,value',[('index',True),('cli_seconds',True),('validation_seconds',0),('scientific_files',[]),('cli_args',['simulate','--until-tick','1'])])
def test_case_metadata_cannot_weaken_execution_or_validation(tmp_path,field,value):
    case=api().prepare_case(case_definitions()[3],tmp_path/'case')
    case[field]=value
    with pytest.raises(ValueError): api().validate_case(case)
