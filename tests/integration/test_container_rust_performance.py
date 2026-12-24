# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Installed optional engine selection, toggle equivalence and native controls."""
from dataclasses import asdict
import json
import pytest
from amsforge.performance.codec import dumps,parse_config
from pathlib import Path


@pytest.mark.parametrize('launcher',('docker','podman'))
@pytest.mark.parametrize('policy',('python','rust'))
@pytest.mark.parametrize('family',('event','mixed'))
def test_installed_rust_engine_smoke(launcher,policy,family,tmp_path):
    from tests.integration.rust_runtime_containers import prepare_rust
    container=prepare_rust(launcher,tmp_path)
    scenario=next(s for s in parse_config(Path('scripts/performance/smoke.json').read_bytes()).scenarios if s.family==family)
    config=dict(schema_version='1.0',warmups=0,repetitions=1,scenarios=[asdict(scenario)])
    (container.artifacts/'config.json').write_bytes(dumps(config))
    result=container.command([f'AMSFORGE_BENCHMARK_LAUNCHER={launcher}',f'AMSFORGE_BENCHMARK_IMAGE_ID={container.identity}',
        'OMP_NUM_THREADS=1','OPENBLAS_NUM_THREADS=1','/opt/amsforge/venv/bin/python','-m','scripts.performance.runner',
        '--config','/artifacts/config.json','--event-engine',policy,'--output-dir','/artifacts/smoke'],entrypoint='env')
    assert result.returncode==0,result.stdout+result.stderr
    summary=json.loads((container.artifacts/'smoke/summary.json').read_bytes())
    assert summary['status']=='success'
    actual='rust' if policy=='rust' and family=='event' else 'python'
    assert all(r['provenance']['event_engine']['actual']==actual for r in summary['trials'])
    assert all(r['provenance']['event_runtime']['build']['rustc'].startswith('rustc 1.75.0 ') for r in summary['trials'])
    paths={r['mode']:container.artifacts/'smoke/trials'/r['id']/'simulation' for r in summary['trials']}
    for mode in ('instrumented','profiled'):
        for name in ('events.ndjson','assignments.ndjson','state.json','probe-observations.ndjson.gz'):
            assert (paths['ordinary']/name).read_bytes()==(paths[mode]/name).read_bytes(),name
    if actual=='rust':
        metrics=json.loads((paths['instrumented'].parent/'telemetry/metrics.json').read_bytes())
        assert metrics['counters']['rust.batch']>0
        assert metrics['counters']['des.dispatch']>0
    else:assert 'event_engine' not in json.loads((paths['ordinary']/'manifest.json').read_bytes())


@pytest.mark.parametrize('launcher',('docker','podman'))
@pytest.mark.parametrize('policy',('python','rust'))
def test_installed_compatibility_constructs_and_modes(launcher,policy,tmp_path):
    from tests.integration.rust_runtime_containers import prepare_rust
    container=prepare_rust(launcher,tmp_path)
    frozen=json.loads(Path('scripts/performance/event-compat.json').read_text())
    config={**frozen,'warmups':0,'repetitions':1}
    (container.artifacts/'compat-smoke.json').write_bytes(dumps(config))
    result=container.command([f'AMSFORGE_BENCHMARK_LAUNCHER={launcher}',f'AMSFORGE_BENCHMARK_IMAGE_ID={container.identity}',
        'OMP_NUM_THREADS=1','OPENBLAS_NUM_THREADS=1','/opt/amsforge/venv/bin/python','-m','scripts.performance.runner',
        '--config','/artifacts/compat-smoke.json','--event-engine',policy,'--output-dir','/artifacts/compat-smoke'],entrypoint='env')
    assert result.returncode==0,result.stdout+result.stderr
    summary=json.loads((container.artifacts/'compat-smoke/summary.json').read_bytes())
    assert summary['status']=='success' and len(summary['trials'])==12
    for row in summary['trials']:
        assert row['provenance']['package_path'].startswith('/opt/amsforge/venv/')
        assert row['provenance']['event_engine']['actual']==policy
        assert row['provenance']['event_runtime']['identity']['protocol_version']==4
    for scenario in frozen['scenarios']:
        paths={r['mode']:container.artifacts/'compat-smoke/trials'/r['id']/'simulation'
               for r in summary['trials'] if r['scenario_id']==scenario['id']}
        for mode in ('instrumented','profiled'):
            for name in ('events.ndjson','assignments.ndjson','state.json','probe-observations.ndjson.gz'):
                assert (paths['ordinary']/name).read_bytes()==(paths[mode]/name).read_bytes(),(scenario['id'],mode,name)

    captured=next(r for r in summary['trials'] if r['scenario_id']=='event-compat-captured' and r['mode']=='ordinary')
    computed=next(r for r in summary['trials'] if r['scenario_id']=='event-compat-computed' and r['mode']=='ordinary')
    saved=lambda row:'/artifacts/compat-smoke/trials/'+row['id']+'/simulation'
    commands=[
        ['probe','inspect','--run',saved(captured),'--format','json','--all','--output','/artifacts/compat-inspect.json'],
        ['probe','export','--run',saved(computed),'--format','csv','--output-dir','/artifacts/compat-csv'],
        ['probe','export','--run',saved(captured),'--format','fst','--tick-period','0.000000001','--output-dir','/artifacts/compat-fst'],
    ]
    for command in commands:
        result=container.command(command)
        assert result.returncode==0,result.stdout+result.stderr
    assert json.loads((container.artifacts/'compat-inspect.json').read_bytes())
    assert list((container.artifacts/'compat-csv').glob('*.csv'))
    assert list((container.artifacts/'compat-fst').glob('*.fst'))
