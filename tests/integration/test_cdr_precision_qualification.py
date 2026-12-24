# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Fixed precision stability budgets with exact rational activity boundaries."""
from copy import deepcopy
from dataclasses import replace
from fractions import Fraction
import importlib
import json
import math
import pytest
from amsforge.verification.model import CDRRun


def helper():return importlib.import_module('tests.integration.cdr_precision_qualification')


def inputs():
    grid=tuple(dict(time=dict(numerator=i,denominator=10**9),vctrl_volts=0.) for i in range(4097))
    run=CDRRun({},(),grid,())
    measurement=dict(locked=True,acquisition_seconds=128e-9,steady_state_frequency_error_ppm=0.,
        phase_error=dict(peak_seconds=0.,bias_seconds=0.),
        recovered_data=dict(compared_bits=512,bit_errors=0),windows=[dict(up_pulses=0,dn_pulses=0) for _ in range(32)])
    return run,measurement


@pytest.mark.parametrize('quantity,limit', [('frequency',10.),('phase_peak',5e-12),('phase_bias',5e-12),('vctrl',100e-6),('pulses',1)])
@pytest.mark.parametrize('outside',[False,True])
def test_precision_limits_are_inclusive(quantity,limit,outside):
    nominal,left=inputs();refined=nominal;right=deepcopy(left)
    delta=math.nextafter(limit,math.inf) if outside else limit
    if quantity=='frequency':right['steady_state_frequency_error_ppm']=delta
    elif quantity.startswith('phase'):right['phase_error']['peak_seconds' if quantity=='phase_peak' else 'bias_seconds']=delta
    elif quantity=='vctrl':refined=replace(refined,vctrl=(dict(time=refined.vctrl[0]['time'],vctrl_volts=delta),*refined.vctrl[1:]))
    else:right['windows'][0]['up_pulses']=2 if outside else 1
    result=helper().compare_precision(nominal,refined,left,right)
    assert result['status']==('failed' if outside else 'passed')


@pytest.mark.parametrize('damage',['lock','acquisition','bits','errors','grid'])
def test_precision_requires_complete_lock_recovery_and_grid(damage):
    run,left=inputs();other=run;right=deepcopy(left)
    if damage=='lock':right['locked']=False
    elif damage=='acquisition':right['acquisition_seconds']=256e-9
    elif damage=='bits':right['recovered_data']['compared_bits']=511
    elif damage=='errors':right['recovered_data']['bit_errors']=1
    else:
        other=replace(run,vctrl=run.vctrl[:-1])
        with pytest.raises(ValueError):helper().compare_precision(run,other,left,right)
        return
    assert helper().compare_precision(run,other,left,right)['status']=='failed'


@pytest.mark.parametrize('denominator',[10**12,10**15])
@pytest.mark.parametrize('outside',[False,True])
def test_high_time_boundary_uses_rational_clipping(denominator,outside):
    run,left=inputs();tick=Fraction(1,10**15) if outside else Fraction(0)
    end=Fraction(1,10**10)+tick
    events=(dict(signal='up',value=1,time=dict(numerator=0,denominator=1)),dict(signal='up',value=0,time=dict(numerator=int(end*denominator),denominator=denominator)))
    if outside and denominator==10**12:events=(events[0],dict(signal='up',value=0,time=dict(numerator=101,denominator=10**12)))
    other=replace(run,events=events)
    assert helper().compare_precision(run,other,left,deepcopy(left))['status']==('failed' if outside else 'passed')


def test_high_time_clips_pulse_straddling_window():
    events=(dict(signal='up',value=1,time={'numerator':127,'denominator':10**9}),dict(signal='up',value=0,time={'numerator':129,'denominator':10**9}))
    assert helper().window_high_time(events,'up',Fraction(0),Fraction(128,10**9))==Fraction(1,10**9)
    assert helper().window_high_time(events,'up',Fraction(128,10**9),Fraction(256,10**9))==Fraction(1,10**9)


def test_precision_summary_binds_all_three_runs(tmp_path):
    runs=tuple(dict(role=role,manifest_sha256=str(i)*64,result_sha256=str(i+3)*64,
        profile_options=dict(zip(('reltol','abstol','vntol'),values)),profile_sha256=str(i+6)*64,
        input_artifacts={'inputs/project.json':'a'*64},observations={'cdr-events.ndjson':'b'*64,'cdr-vctrl.ndjson':'c'*64})
        for i,(role,values) in enumerate([('nominal-1',(1e-6,1e-12,1e-9)),('nominal-2',(1e-6,1e-12,1e-9)),('refined',(5e-7,5e-13,5e-10))],1))
    run,measurements=inputs();comparison=helper().compare_precision(run,run,measurements,deepcopy(measurements))
    path=tmp_path/'summary.json';helper().write_precision_summary(path,runs=runs,comparisons=comparison)
    original=path.read_bytes();helper().write_precision_summary(path,runs=runs,comparisons=comparison)
    assert original==path.read_bytes()
    assert len(json.loads(original)['runs'])==3
    assert all('limit' in check and 'difference' in check for check in comparison['checks'])
    with pytest.raises(ValueError):helper().write_precision_summary(path,runs=runs[:2],comparisons=comparison)


def test_measured_simulation_preserves_failure_evidence(tmp_path,monkeypatch):
    from types import SimpleNamespace
    def execute(command,**kwargs):
        assert command[:3]==['/usr/bin/time','-v','-o']
        from pathlib import Path
        Path(command[3]).write_text('Maximum resident set size (kbytes): 12345\n')
        return SimpleNamespace(returncode=1,stdout='native failed',stderr='diagnostic')
    monkeypatch.setattr('subprocess.run',execute)
    result=helper().run_measured_simulation(['--project','missing','--output-dir',str(tmp_path/'no-result')],tmp_path/'evidence')
    assert result['exit_code']==1 and result['max_rss_kib']==12345 and result['wall_seconds']>=0
    assert (tmp_path/'evidence/stdout.txt').read_text()=='native failed'
    assert (tmp_path/'evidence/stderr.txt').read_text()=='diagnostic'
    assert not (tmp_path/'no-result').exists()
