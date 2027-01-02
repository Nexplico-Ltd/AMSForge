# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import hashlib
import json
import math
from fractions import Fraction
from pathlib import Path
import pytest
from tests.cp_pll_workspace import native_worker_for_tests,sources_for_tests
from benchmarks.cp_pll.measure import lpf_expected,read_trace,within_tolerance
from benchmarks.cp_pll.reference.vco import vco_reference
from tests.integration.cp_pll_containers import prepare

ROOT=Path(__file__).parents[2]/'benchmarks/cp_pll'


def voltage(actual,expected):
    assert within_tolerance(actual,expected,atol=1e-6,rtol=1e-4),(actual,expected)


def current(actual,expected):
    assert within_tolerance(actual,expected,atol=1e-10,rtol=1e-3),(actual,expected)


def injected_lpf(t):
    # Closed-form convolution of a 1 ns ramp followed by constant current.
    elapsed=max(t-1e-9,0.);duration=1e-9;tau=25000*250e-12*5e-12/255e-12
    ramp=min(elapsed,duration)
    delta=1e-4*25000*250/255*(ramp/duration+tau/duration*math.expm1(-ramp/tau))
    if elapsed>duration:
        final=1e-4*25000*250/255
        delta=final+(delta-final)*math.exp(-(elapsed-duration)/tau)
    charge=1e-4*(ramp*ramp/(2*duration)+max(elapsed-duration,0.))/255e-12
    return charge+250/255*delta,charge-5/255*delta


@pytest.mark.parametrize('launcher',('docker','podman'))
def test_pinned_adapted_blocks(launcher,tmp_path):
    source=sources_for_tests()
    container=prepare(launcher,tmp_path,source_dir=source,native_worker=native_worker_for_tests())
    reports={}
    def simulate(name,model,deck):
        result=container.command(['simulate',f'/workspace/benchmarks/cp_pll/adapted/{model}.vams',
           '--testbench',f'/workspace/benchmarks/cp_pll/blocks/{deck}.cir',
           '--output-dir',f'/artifacts/{name}'])
        assert result.returncode==0,result.stdout+result.stderr
        manifest=json.loads((container.artifacts/name/'manifest.json').read_text())
        assert manifest['project_revision']==container.revision
        assert manifest['source_sha256']==hashlib.sha256((source/'adapted'/f'{model}.vams').read_bytes()).hexdigest()
        return container.artifacts/name/'trace.dat'
    for up,dn in ((0,0),(1,0),(0,1),(1,1)):
        rows=read_trace(simulate(f'cp-{up}{dn}','cp',f'cp-{up}{dn}'),('scale','out','source_current'))
        expected=(up-dn)*1e-4+.9/1e8
        for row in rows:voltage(row['out'],.9);current(-row['source_current'],expected)
        reports[f'cp-{up}{dn}']={'rows':len(rows),'expected_current':expected}
    rows=read_trace(simulate('lpf-voltage','lpf','lpf-voltage'),('time','vin','vout','source_current'))
    for row in rows:
        expected_v,expected_i=lpf_expected(row['time']);voltage(row['vout'],expected_v)
        if all(abs(row['time']-corner)>2e-9 for corner in (1e-6,2e-6)):
            current(-row['source_current'],expected_i)
    reports['lpf-voltage']={'rows':len(rows),'horizon_seconds':rows[-1]['time']}
    rows=read_trace(simulate('lpf-current','lpf','lpf-current'),('time','vin','vout'))
    for row in rows:
        expected_v,expected_w=injected_lpf(row['time']);voltage(row['vin'],expected_v);voltage(row['vout'],expected_w)
    assert rows[-1]['time']==pytest.approx(2e-6,abs=1e-15)
    reports['lpf-current']={'rows':len(rows),'horizon_seconds':rows[-1]['time'],
       'dc_shunt_ohms':1e12,'maximum_shunt_voltage_error_bound':1e-6}
    for label,bias in (('low',0.),('nominal',.9),('high',1.8)):
        result=container.command(['simulate','--project','/workspace/benchmarks/cp_pll/vco-block.project.json',
          '--bridges','/workspace/benchmarks/cp_pll/vco-block.bridges.json',
          '--testbench',f'/workspace/benchmarks/cp_pll/blocks/vco-{label}.cir',
          '--numerical-policy','/workspace/benchmarks/cp_pll/closed_loop_policy.json',
          '--until-tick','500000','--output-dir',f'/artifacts/vco-{label}'])
        assert result.returncode==0,result.stdout+result.stderr
        output=container.artifacts/f'vco-{label}'
        engine=json.loads((output/'manifest.json').read_text())['event_engine']
        assert engine['implementation']=='native-worker'
        mapping=json.loads((output/'origin-map.json').read_text())
        symbol=next(s['symbol'] for s in mapping['symbols'] if s['qualified']=='vco_block.clock')
        ticks=tuple(int(Fraction(**r['time'])*10**15) for r in map(json.loads,(output/'assignments.ndjson').read_text().splitlines()) if r['target']==symbol)
        assert ticks==vco_reference(((0,bias),),500000)
        reports[f'vco-{label}']={'edges':list(ticks),'bias':bias}
    (container.artifacts/'block-acceptance.json').write_text(json.dumps(dict(
       revision=container.revision,image=container.image,image_id=container.identity,
       launcher=launcher,policy=json.loads((ROOT/'closed_loop_policy.json').read_text()),blocks=reports),sort_keys=True,indent=2)+'\n')
