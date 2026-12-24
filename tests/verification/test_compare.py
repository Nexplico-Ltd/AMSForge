# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from copy import deepcopy
from dataclasses import replace
import math
from pathlib import Path

import pytest

from amsforge.verification.reference import load_reference

ROOT=Path(__file__).resolve().parents[2]/'benchmarks/cdr'


@pytest.fixture
def comparison_case():
    reference=load_reference(ROOT)
    golden=deepcopy(reference.golden)
    m=golden['measurements'];m['acquisition_seconds']=0.0
    m['steady_state_frequency_error_ppm']=0.0
    m['phase_error']=dict(peak_seconds=0.0,bias_seconds=0.0)
    m['control']['trajectory_volts']=[0.0]*4097
    for window in m['windows']:
        for name in ('up_pulses','dn_pulses','up_high_seconds','dn_high_seconds'):window[name]=0
    return deepcopy(m),replace(reference,golden=golden)


def compare(dut,reference):
    from amsforge.verification.compare import compare_cdr
    return compare_cdr(dut,reference)


def test_all_families_pass_exact_reference(comparison_case):
    families=compare(*comparison_case)
    assert set(families)=={'acquisition','frequency','phase','control','activity','recovered_data'}
    assert all(family['status']=='passed' for family in families.values())


@pytest.mark.parametrize('quantity,family,limit',[
    ('acquisition','acquisition',1.28e-7),('frequency','frequency',100.0),
    ('peak','phase',5e-11),('bias','phase',5e-11),('control','control',.001),
    ('up_seconds','activity',1e-9),('dn_seconds','activity',1e-9)])
@pytest.mark.parametrize('outside',[False,True])
def test_each_float_budget_boundary(comparison_case,quantity,family,limit,outside):
    dut,reference=comparison_case
    value=math.nextafter(limit,math.inf) if outside else limit
    if quantity=='acquisition':dut['acquisition_seconds']=value
    elif quantity=='frequency':dut['steady_state_frequency_error_ppm']=value
    elif quantity in ('peak','bias'):dut['phase_error'][quantity+'_seconds']=value
    elif quantity=='control':dut['control']['trajectory_volts'][4096]=value
    else:dut['windows'][31][quantity.split('_')[0]+'_high_seconds']=value
    result=compare(dut,reference)
    assert result[family]['status']==('failed' if outside else 'passed')


@pytest.mark.parametrize('signal',['up','dn'])
@pytest.mark.parametrize('count',[10,11])
def test_pulse_budget_boundary(comparison_case,signal,count):
    dut,reference=comparison_case;dut['windows'][0][signal+'_pulses']=count
    assert compare(dut,reference)['activity']['status']==('passed' if count==10 else 'failed')


def test_control_records_both_relative_and_engineering_limits(comparison_case):
    dut,reference=comparison_case
    golden=deepcopy(reference.golden);golden['measurements']['control']['trajectory_volts'][1]=.1
    dut['control']['trajectory_volts'][1]=.1015
    checks=compare(dut,replace(reference,golden=golden))['control']['checks']
    check=next(check for check in checks if check['id']=='control/1')
    assert check['limits']=={'comparison_volts':.002,'engineering_volts':.001}
    assert check['status']=='failed'


def test_window_failures_cannot_cancel_in_aggregate(comparison_case):
    dut,reference=comparison_case
    dut['windows'][0]['up_pulses']=11;dut['windows'][1]['dn_pulses']=11
    assert compare(dut,reference)['activity']['status']=='failed'


def test_acquisition_difference_allows_different_recovery_counts(comparison_case):
    dut,reference=comparison_case
    dut['acquisition_seconds']=1.28e-7;dut['recovered_data']['compared_bits']=3840
    assert compare(dut,reference)['recovered_data']['status']=='passed'


def test_no_lock_is_failure_with_unavailable_recovery(comparison_case):
    dut,reference=comparison_case;dut['locked']=False;dut['acquisition_seconds']=None
    result=compare(dut,reference)
    assert result['acquisition']['status']=='failed'
    assert result['recovered_data']['status']=='unavailable'
    assert all(check['reason'] for check in result['recovered_data']['checks'])


@pytest.mark.parametrize('damage',['count','errors'])
def test_too_few_bits_or_errors_fail_recovery(comparison_case,damage):
    dut,reference=comparison_case
    dut['recovered_data']['compared_bits' if damage=='count' else 'bit_errors']=511 if damage=='count' else 1
    assert compare(dut,reference)['recovered_data']['status']=='failed'
