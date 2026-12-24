# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Pinned physical derivative acceptance with independent equations/circuits."""
import bisect
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess

import pytest
from tests.cp_pll_workspace import sources_for_tests, container_source_mounts
from tests.integration.container_build import BASE_IMAGE, BASE_DIGEST, build_command
from benchmarks.cp_pll.measure import (
    CORNER_WINDOW, CURRENT_ATOL, CURRENT_RTOL, VOLTAGE_ATOL, VOLTAGE_RTOL,
    lpf_expected, read_trace, within_tolerance,
)
from tests.integration.test_container_mixed_cli import BASE_DIGEST, BASE_IMAGE, run, user_args

ROOT=Path(__file__).parents[2]
BENCH=ROOT/'benchmarks/cp_pll'
_MATCHED={}


def _assert_voltage(actual,expected):
    assert within_tolerance(actual,expected,atol=VOLTAGE_ATOL,rtol=VOLTAGE_RTOL),(actual,expected)


def _assert_current(actual,expected):
    assert within_tolerance(actual,expected,atol=CURRENT_ATOL,rtol=CURRENT_RTOL),(actual,expected)


def _away_from_corners(time):
    return all(abs(time-c)>CORNER_WINDOW for c in (1e-6,2e-6))


def _reference_at(rows,times,time):
    index=bisect.bisect_left(times,time)
    if index<len(rows) and abs(times[index]-time)<1e-18:
        return rows[index]
    if index==0 or index==len(rows):
        return None
    left,right=rows[index-1],rows[index]
    if any(left['time']<c<right['time'] for c in (1e-6,2e-6)):
        return None
    fraction=(time-left['time'])/(right['time']-left['time'])
    return {key:left[key]+fraction*(right[key]-left[key]) for key in left}


def _prepare_derivative_container(launcher,tmp_path,source=None):
    required=(os.environ.get('AMSFORGE_REQUIRE_DERIVATIVE_CONTAINERS')=='1'
              or source is not None and os.environ.get('AMSFORGE_REQUIRE_CP_PLL_CONTAINERS')=='1')
    try:
        available=shutil.which(launcher) and run([launcher,'info'],timeout=30).returncode==0
    except (OSError,subprocess.TimeoutExpired):
        available=False
    if not available:
        if required:pytest.fail(f'required derivative launcher {launcher} unavailable')
        pytest.skip(f'{launcher} unavailable')
    revision=run(['git','rev-parse','HEAD']).stdout.strip()
    prepared=run(['sh','docker/prepare-context.sh'])
    assert prepared.returncode==0,prepared.stderr
    context=Path(prepared.stdout.strip())
    image=f'localhost/amsforge-derivatives-ci:{launcher}-{revision[:12]}'
    try:
        built=run(build_command(launcher, context, 'docker/Dockerfile.ci', image, revision),timeout=3600)
        assert built.returncode==0,built.stdout+built.stderr
    finally:
        shutil.rmtree(context)
    artifacts=tmp_path/f'{launcher}-artifacts';artifacts.mkdir()
    prefix=[launcher,'run','--rm','--network','none','--read-only','--tmpfs','/tmp:rw,nosuid,size=64m',
            *user_args(launcher),'--volume',f'{ROOT}:/workspace:ro',
            *(container_source_mounts(source) if source is not None else []),
            '--volume',f'{artifacts}:/artifacts']
    environment=run([*prefix,image,'env'],timeout=60)
    assert environment.returncode==0,environment.stderr
    for text in (f'project_revision: "{revision}"',f'base_image: "{BASE_IMAGE}"',f'image_digest: "{BASE_DIGEST}"'):
        assert text in environment.stdout
    (artifacts/'environment.yaml').write_text(environment.stdout)
    image_id=run([launcher,'image','inspect','--format','{{.Id}}',image]).stdout.strip()

    return prefix,image,artifacts,revision,image_id


@pytest.mark.parametrize('launcher',('docker','podman'))
def test_pinned_derivative_acceptance(launcher,tmp_path):
    prefix,image,artifacts,revision,image_id=_prepare_derivative_container(launcher,tmp_path)
    source_root=BENCH
    def simulate(name,model):
        result=run([*prefix,image,'simulate',f'/workspace/benchmarks/cp_pll/{model}',
                    '--testbench',f'/workspace/benchmarks/cp_pll/{name.split("-")[0] if name.startswith("lpf-") else name}.cir',
                    '--output-dir',f'/artifacts/{name}'],timeout=1800)
        assert result.returncode==0,result.stdout+result.stderr
        manifest=json.loads((artifacts/name/'manifest.json').read_text())
        assert manifest['source_sha256']==hashlib.sha256((source_root/model).read_bytes()).hexdigest()
        assert manifest['project_revision']==revision
        return artifacts/name

    dc=read_trace(simulate('capacitor-dc','capacitor.vams')/'trace.dat',('scale','vp','source_current'))
    for row in dc:_assert_current(-row['source_current'],0)
    for name in ('capacitor-ramp','capacitor-differential'):
        columns=('time','vp','vn','source_current') if name.endswith('differential') else ('time','vp','source_current')
        rows=read_trace(simulate(name,'capacitor.vams')/'trace.dat',columns)
        for row in rows:
            if _away_from_corners(row['time']):
                expected=1e-3 if 1e-6<row['time']<2e-6 else 0
                _assert_current(-row['source_current'],expected)
            if name.endswith('differential'):
                _assert_voltage(row['vn'],0.3)
                _assert_voltage(row['vp']-row['vn'],min(max((row['time']-1e-6)*1e6,0),1))
    rc=read_trace(simulate('capacitor-rc','capacitor.vams')/'trace.dat',('time','vp'))
    for row in rc:
        elapsed=max(row['time']-1e-6,0)
        _assert_voltage(row['vp'],-math.expm1(-elapsed/1e-6))
    evidence={'revision':revision,'launcher':launcher,'image':image,'image_id':image_id,
              'base_image':BASE_IMAGE,'base_digest':BASE_DIGEST,'scope':'independent capacitor probes',
              'trace_sha256':{name:hashlib.sha256((artifacts/name/'trace.dat').read_bytes()).hexdigest()
                              for name in ('capacitor-dc','capacitor-ramp','capacitor-differential','capacitor-rc')}}
    (artifacts/'acceptance.json').write_text(json.dumps(evidence,sort_keys=True,indent=2)+'\n')


@pytest.mark.parametrize('launcher',('docker','podman'))
def test_pinned_external_lpf_acceptance(launcher,tmp_path):
    source_root=sources_for_tests()
    prefix,image,artifacts,revision,image_id=_prepare_derivative_container(launcher,tmp_path,source_root)
    def simulate(name,model):
        result=run([*prefix,image,'simulate',f'/external-cp-pll/{model}',
                    '--testbench',f'/workspace/benchmarks/cp_pll/{name.split("-")[0] if name.startswith("lpf-") else name}.cir',
                    '--output-dir',f'/artifacts/{name}'],timeout=1800)
        assert result.returncode==0,result.stdout+result.stderr
        manifest=json.loads((artifacts/name/'manifest.json').read_text())
        assert manifest['source_sha256']==hashlib.sha256((source_root/model).read_bytes()).hexdigest()
        assert manifest['project_revision']==revision
        return artifacts/name

    invalid=run([*prefix,image,'simulate','/workspace/benchmarks/cp_pll/upstream/lpf.vams',
                 '--testbench','/workspace/benchmarks/cp_pll/lpf.cir','--output-dir','/artifacts/original'])
    assert invalid.returncode!=0 and 'input port' in invalid.stderr,invalid.stdout+invalid.stderr
    assert not (artifacts/'original').exists()
    runs=[simulate(f'lpf-{n}','lpf_inout.vams') for n in (1,2)]
    for n in (1,2):
        emitted=run([*prefix,image,'compile','/external-cp-pll/lpf_inout.vams',
                     '--emit-ir',f'/artifacts/lpf-{n}.ir.json'])
        assert emitted.returncode==0,emitted.stderr
    stable={'model.ir.json':(artifacts/'lpf-1.ir.json').read_bytes()}
    assert stable['model.ir.json']==(artifacts/'lpf-2.ir.json').read_bytes()
    for name in ('model.va','model.cir'):
        stable[name]=(runs[0]/name).read_bytes()
        assert stable[name]==(runs[1]/name).read_bytes()
    for other in _MATCHED.values():assert stable==other
    _MATCHED[launcher]=stable
    columns=('time','vin','vout','source_current')
    all_rows=[read_trace(directory/'trace.dat',columns) for directory in runs]
    metrics={'max_voltage_error':0.0,'max_current_error':0.0}
    for rows in all_rows:
        assert rows[-1]['time']==pytest.approx(50e-6,abs=1e-15)
        assert len(rows)>10000
        for row in rows:
            voltage,current=lpf_expected(row['time'])
            _assert_voltage(row['vout'],voltage)
            metrics['max_voltage_error']=max(metrics['max_voltage_error'],abs(row['vout']-voltage))
            if _away_from_corners(row['time']):
                _assert_current(-row['source_current'],current)
                metrics['max_current_error']=max(metrics['max_current_error'],abs(-row['source_current']-current))
    (artifacts/'reference').mkdir()
    reference=run([*prefix,'--entrypoint','/bin/sh',image,'-c',
                   'cd /artifacts/reference && ngspice -b /workspace/benchmarks/cp_pll/lpf-reference.cir > ngspice.stdout 2> ngspice.stderr'])
    assert reference.returncode==0,reference.stdout+reference.stderr
    rows=read_trace(artifacts/'reference/trace.dat',columns)
    times=[r['time'] for r in rows]
    for row in rows:
        voltage,current=lpf_expected(row['time']);_assert_voltage(row['vout'],voltage)
        if _away_from_corners(row['time']):_assert_current(-row['source_current'],-current)
    comparisons=0
    for row in all_rows[0]:
        matched=_reference_at(rows,times,row['time'])
        if matched is not None:
            _assert_voltage(row['vout'],matched['vout'])
            if _away_from_corners(row['time']):
                _assert_current(-row['source_current'],matched['source_current'])
            comparisons+=1
    assert comparisons>10000
    evidence={'revision':revision,'launcher':launcher,'image':image,'image_id':image_id,
              'base_image':BASE_IMAGE,'base_digest':BASE_DIGEST,'header_profile_version':'1',
              'provenance':json.loads((BENCH/'provenance.json').read_text()),'metrics':metrics,
              'solver':{'reltol':1e-6,'abstol':1e-12,'vntol':1e-9,'method':'trap','max_step_seconds':1e-9},
              'tolerances':{'voltage_atol':VOLTAGE_ATOL,'voltage_rtol':VOLTAGE_RTOL,'current_atol':CURRENT_ATOL,'current_rtol':CURRENT_RTOL},
              'artifacts':{name:hashlib.sha256(data).hexdigest() for name,data in stable.items()}}
    (artifacts/'acceptance.json').write_text(json.dumps(evidence,sort_keys=True,indent=2)+'\n')
