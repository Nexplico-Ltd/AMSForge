# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import hashlib
import json
from pathlib import Path
import pytest
from tests.cp_pll_workspace import sources_for_tests
from benchmarks.cp_pll.measure import lpf_expected, read_trace, within_tolerance
from amsforge.frontend.analyzer import analyze_source
from amsforge.ir import build_analog_ir

ROOT=Path(__file__).parents[2]/'benchmarks/cp_pll'


def test_lpf_provenance_and_only_port_adaptation():
    provenance=json.loads((ROOT/'provenance.json').read_text())
    source=sources_for_tests()
    original=(source/'upstream/lpf.vams').read_bytes();adapted=(source/'lpf_inout.vams').read_bytes()
    assert hashlib.sha256(original).hexdigest()==provenance['original_sha256']
    assert hashlib.sha256(adapted).hexdigest()==provenance['adapted_sha256']
    assert adapted==original.replace(b'input in;',b'inout in;')
    # The original loads its input with a current, which needs no port adaptation (ADR-049).
    assert build_analog_ir(analyze_source(source/'upstream/lpf.vams')).schema_version=='1.9'
    assert build_analog_ir(analyze_source(source/'lpf_inout.vams')).schema_version=='1.9'


def test_lpf_independent_expected_voltage_and_current():
    assert lpf_expected(0)==(0,0)
    voltage,current=lpf_expected(1.5e-6)
    assert voltage==pytest.approx(0.019477164916,abs=1e-11)
    assert current==pytest.approx(-24.220913403e-6,abs=1e-14)
    end,_=lpf_expected(2e-6)
    assert end==pytest.approx(0.075898681039,abs=1e-11)
    held,held_current=lpf_expected(8.25e-6)
    assert held==pytest.approx(0.660042123195,abs=1e-11)
    assert held_current<0
    assert not within_tolerance(-current,current,atol=1e-10,rtol=1e-3)


def test_measurements_reject_bad_values_and_inaccurate_trace():
    for bad in [float('nan'),float('inf'),float('-inf')]:
        assert not within_tolerance(bad,1,atol=1e-6,rtol=1e-4)
    assert not within_tolerance(0.99,1,atol=1e-6,rtol=1e-4)
    assert within_tolerance(1.00001,1,atol=1e-6,rtol=1e-4)


@pytest.mark.parametrize('text',['0 1\n1\n','0 nan\n','0 1 wrong\n','1 1\n0 1\n',''])
def test_read_trace_rejects_incomplete_or_nonfinite_data(tmp_path,text):
    path=tmp_path/'trace.dat';path.write_text(text)
    with pytest.raises(ValueError):read_trace(path,('time','voltage'))


def test_read_trace_uses_explicit_columns_and_sample_times(tmp_path):
    path=tmp_path/'trace.dat';path.write_text('0 0\n2.5e-9 0.3\n')
    assert read_trace(path,('time','voltage'))==({'time':0.0,'voltage':0.0},{'time':2.5e-9,'voltage':0.3})
    with pytest.raises(ValueError):read_trace(path,('time','time'))
