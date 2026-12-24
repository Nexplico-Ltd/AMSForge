# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Installed performance smoke and measurement equivalence in both launchers."""
from dataclasses import asdict
import json
from pathlib import Path

import pytest

from amsforge.performance.codec import dumps, parse_config
from tests.integration.cp_pll_containers import prepare


@pytest.mark.parametrize('launcher', ('docker', 'podman'))
@pytest.mark.parametrize('family', ('event', 'mixed'))
def test_installed_performance_smoke(launcher, family, tmp_path):
    container = prepare(launcher, tmp_path)
    config = parse_config(Path('scripts/performance/smoke.json').read_bytes())
    scenario = next(s for s in config.scenarios if s.family == family)
    (container.artifacts/'config.json').write_bytes(dumps(dict(schema_version='1.0', warmups=0, repetitions=1,
                                                             scenarios=[asdict(scenario)])))
    result = container.command([f'AMSFORGE_BENCHMARK_LAUNCHER={launcher}',
        f'AMSFORGE_BENCHMARK_IMAGE_ID={container.identity}', 'OMP_NUM_THREADS=1', 'OPENBLAS_NUM_THREADS=1',
        '/opt/amsforge/venv/bin/python', '-m', 'scripts.performance.runner',
        '--config', '/artifacts/config.json', '--output-dir', '/artifacts/baseline'], entrypoint='env')
    assert result.returncode == 0, result.stdout+result.stderr
    summary = json.loads((container.artifacts/'baseline/summary.json').read_bytes())
    assert summary['status'] == 'success'
    assert {r['mode'] for r in summary['trials']} == {'ordinary', 'instrumented', 'profiled'}
    assert all(r['provenance']['package_path'].startswith('/opt/amsforge/venv/') for r in summary['trials'])
    assert all(r['provenance']['revision'] == container.revision for r in summary['trials'])
    runs = {r['mode']: container.artifacts/'baseline/trials'/r['id'] for r in summary['trials']}
    for mode in ('instrumented', 'profiled'):
        for name in ('model.ir.json', 'origin-map.json', 'events.ndjson', 'assignments.ndjson', 'state.json',
                     'probe-recording.json', 'probe-observations.ndjson.gz'):
            assert (runs['ordinary']/'simulation'/name).read_bytes() == (runs[mode]/'simulation'/name).read_bytes(), name
    if family == 'mixed':
        for name in ('synchronization.ndjson', 'voltages.ndjson'):
            assert (runs['ordinary']/'simulation'/name).read_bytes() == (runs['instrumented']/'simulation'/name).read_bytes()
        metrics = json.loads((runs['profiled']/'telemetry/worker/metrics.json').read_bytes())
        assert metrics['counters']['des.dispatch'] > 0
        assert metrics['counters']['analog.advance'] > 0
        assert metrics['counters']['callback.data'] > 0
        profile = (runs['profiled']/'telemetry/worker/profile.txt').read_text()
        assert '_dispatch' in profile
        for trial in summary['trials']:
            assert trial['provenance']['native_run']['ngspice_shared_library_sha256']
        from scripts.performance.workloads import check_semantics
        voltage_path = runs['ordinary']/'simulation/voltages.ndjson'
        original = voltage_path.read_bytes()
        try:
            voltage_path.write_bytes(original.splitlines(keepends=True)[0])
            with pytest.raises(ValueError, match='coverage'):
                check_semantics(scenario, runs['ordinary']/'simulation')
        finally:
            voltage_path.write_bytes(original)
