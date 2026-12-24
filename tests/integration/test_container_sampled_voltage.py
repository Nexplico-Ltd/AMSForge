# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import json
import pytest
from tests.integration.cp_pll_containers import prepare


@pytest.mark.parametrize('launcher',('docker','podman'))
def test_pinned_capacitor_arrival_sampling(launcher,tmp_path):
    container=prepare(launcher,tmp_path)
    result=container.command(['/opt/amsforge/venv/bin/python','-B',
       '/workspace/tests/backend/run_sampled_voltage.py','/artifacts/sampled.json'],entrypoint='env')
    assert result.returncode==0,result.stdout+result.stderr
    report=json.loads((container.artifacts/'sampled.json').read_text())
    assert len(report['samples'])>=2
    assert len(report['ngspice_shared_library_sha256'])==64
    report.update(revision=container.revision,image=container.image,image_id=container.identity,launcher=launcher)
    (container.artifacts/'acceptance.json').write_text(json.dumps(report,sort_keys=True,indent=2)+'\n')


@pytest.mark.parametrize('launcher',('docker','podman'))
def test_pinned_project_streams_computed_clock(launcher,tmp_path):
    from fractions import Fraction
    container=prepare(launcher,tmp_path)
    base='/workspace/tests/integration/fixtures/sampled_project'
    result=container.command(['simulate','--project',base+'.json','--bridges',base+'.bridges.json',
       '--testbench',base+'.cir','--cosim-backend','python','--event-engine','python','--until-tick','500000','--output-dir','/artifacts/project'])
    assert result.returncode==0,result.stdout+result.stderr
    output=container.artifacts/'project'
    mapping=json.loads((output/'origin-map.json').read_text())
    symbol=next(s['symbol'] for s in mapping['symbols'] if s['qualified']=='sampled_project.clk')
    records=list(map(json.loads,(output/'assignments.ndjson').read_text().splitlines()))
    edges=[Fraction(r['time']['numerator'],r['time']['denominator'])*10**15 for r in records if r['target']==symbol]
    assert edges==[49777*i for i in range(1,11)]
    manifest=json.loads((output/'manifest.json').read_text())
    assert manifest['status']=='completed' and manifest['ir_schema_version']=='1.10'
    assert manifest['project_revision']==container.revision
    assert manifest['capacitor_state_nodes']==['out']
    for name in ('events','synchronization','sampled-voltages','voltages'):
        assert (output/(name+'.ndjson')).stat().st_size>0
