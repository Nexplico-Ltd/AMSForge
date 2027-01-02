# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import hashlib
import json
from pathlib import Path
import subprocess
import pytest
from tests.cp_pll_workspace import native_worker_for_tests,sources_for_tests
from tests.integration import cp_pll_containers

ROOT=Path(__file__).parents[2]/'benchmarks/cp_pll'
_MATCHED={}
FROZEN_INPUT_SHA256={
    'closed_loop_policy.json':'bd9cdadc53b379304ce0f2c34290ced1a5742875aa46c1ffba321766ed12e9f1',
    'reference/provenance.json':'a74c655587a27b8cceb9e9b27381ee04a321d8cbb0fe293029001f84256ec730',
    'reference/golden/nominal.json':'3a0cfdea927e381416a5dbd22be1ad66ad2aea6654091c4637619739d7bf5c2c',
    'reference/golden/continuous.json':'58956d45e38fa22543a7575f87c6a0e40a3dd86a18d9361c2dbd831428b97a43',
}


def verify_frozen_inputs():
    for name,expected in FROZEN_INPUT_SHA256.items():
        actual=hashlib.sha256((ROOT/name).read_bytes()).hexdigest()
        assert actual==expected,f'frozen CP-PLL acceptance input changed: {name}'


def test_frozen_closed_loop_inputs_match_accepted_hashes():
    verify_frozen_inputs()


@pytest.mark.parametrize('launcher',('docker','podman'))
def test_nominal_closed_loop_requires_lock_and_reference_agreement(launcher,tmp_path):
    verify_frozen_inputs()
    assert (ROOT/'pll.project.json').is_file(),'compose only after the independent reference gate'
    config=json.loads((ROOT/'pll.bridges.json').read_text())
    assert config['backends']['ngspice']['sampled_real'][0]['node']=='cp_out'
    source=sources_for_tests()
    assert '.N(200)' in (source/'adapted/pll_top.vams').read_text()
    container=cp_pll_containers.prepare(launcher,tmp_path,source_dir=source,native_worker=native_worker_for_tests())
    reports=[];stable=None;nominal_traces=[]
    for name,step in (('nominal-1',10),('nominal-2',10),('convergence',2)):
        # The 30-minute simulator budget excludes large-trace normalization and
        # container teardown; leave ten minutes for those outer-command costs.
        result=container.command(['/opt/amsforge/venv/bin/python','-B',
          '/workspace/tests/backend/run_cp_pll_closed_loop.py','--name',name,'--step-ps',str(step)],
          entrypoint='env',timeout=2400)
        assert result.returncode==0,result.stdout+result.stderr
        output=container.artifacts/name
        report=json.loads((container.artifacts/(name+'-acceptance.json')).read_text())
        assert report['status']=='accepted' and report['measurements']['locked']
        assert report['manifest']['project_revision']==container.revision
        assert report['manifest']['event_engine']['implementation']=='native-worker'
        assert report['resources']['wall_seconds']<=1800
        if step==10:assert report['resources']['combined_peak_rss_bytes']<=512*1024**2
        canonical={n:(output/n).read_bytes() for n in ('model.ir.json','model.va','model.cir','origin-map.json')}
        if stable is None:stable=canonical
        else:assert stable==canonical
        if step==10:nominal_traces.append({n:report['trace_sha256'][n] for n in ('assignments.ndjson','voltages.ndjson','sampled-voltages.ndjson')})
        reports.append(report)
        if name=='nominal-2':cp_pll_containers.discard_redundant_run_output(output)
    assert nominal_traces[0]==nominal_traces[1]
    for other in _MATCHED.values():assert stable==other
    _MATCHED[launcher]=stable
    from tests.integration.cp_pll_closed_loop_checks import compare_runs
    compare_runs(container.artifacts/'nominal-1',container.artifacts/'convergence',json.loads((ROOT/'closed_loop_policy.json').read_text()))
    for name in ('nominal-1','convergence'):
        cp_pll_containers.prune_run_output(container.artifacts/name)
    (container.artifacts/'closed-loop-acceptance.json').write_text(json.dumps(dict(status='accepted',launcher=launcher,
        revision=container.revision,image=container.image,image_id=container.identity,runs=reports),sort_keys=True,indent=2)+'\n')


@pytest.mark.parametrize('launcher',('docker','podman'))
@pytest.mark.parametrize('missing',('cli','engine'))
def test_required_launchers_cannot_skip(monkeypatch,tmp_path,launcher,missing):
    monkeypatch.setenv('AMSFORGE_REQUIRE_CP_PLL_CONTAINERS','1')
    monkeypatch.setattr(cp_pll_containers.shutil,'which',lambda _: None if missing=='cli' else '/usr/bin/'+launcher)
    monkeypatch.setattr(cp_pll_containers,'run',lambda *args,**kw:subprocess.CompletedProcess(args,1,'','engine unavailable'))
    with pytest.raises(pytest.fail.Exception,match='required CP-PLL launcher'):
        cp_pll_containers.prepare(launcher,tmp_path)
