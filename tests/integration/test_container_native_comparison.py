# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""The no-go path refuses whole-source translation instead of faking comparison."""
import json

import pytest

from tests.integration.native_xspice_containers import LIBRARY, ROOT, invocation, selected_image


@pytest.mark.parametrize('launcher', ['docker', 'podman'])
@pytest.mark.parametrize('workload', ['rc_constant', 'edge_capture'])
def test_container_native_rejection_is_explicit(launcher, workload, tmp_path):
    image = selected_image(launcher)
    artifacts = tmp_path / launcher
    artifacts.mkdir()
    probe = invocation(launcher, image, artifacts, ['tests/backend/native_capability_probe.py',
        '--library', LIBRARY, '--output-dir', '/artifacts/capability'])
    assert probe.returncode == 0, probe.stdout + probe.stderr
    source = (ROOT / 'tests/integration/fixtures/mixed_rc_feedback.vams').read_bytes()
    if workload == 'edge_capture':
        source = source.replace(b'reacted = 1', b'reacted = sense')
    source_name = f'{workload}.vams'
    (artifacts / source_name).write_bytes(source)
    results = []
    for number in (1, 2):
        result = invocation(launcher, image, artifacts, ['scripts/m51-native-ngspice.py',
            '--engine', 'native', '--source', f'/artifacts/{source_name}',
            '--bridges', '/workspace/tests/integration/fixtures/mixed_rc_feedback.bridges.json',
            '--testbench', '/workspace/tests/integration/fixtures/mixed_rc_feedback.cir',
            '--until-tick', '4000000', '--library', LIBRARY,
            '--capability', '/artifacts/capability/capability.json', '--output-dir', f'/artifacts/run-{number}'])
        assert result.returncode == 1, result.stdout + result.stderr
        record = json.loads(result.stdout)
        assert record['status'] == 'rejected'
        assert any(d['span'] and d['span']['path'].endswith(source_name)
                   for d in record['diagnostics'])
        assert any(d['config_path'] and d['pointer'] for d in record['diagnostics'])
        assert not (artifacts / f'run-{number}').exists()
        (artifacts / f'rejection-{number}.json').write_text(result.stdout)
        results.append(record)
    assert results[0] == results[1]


@pytest.mark.parametrize('launcher', ['docker', 'podman'])
def test_container_external_reference_is_explicitly_unqualified(launcher, tmp_path):
    image = selected_image(launcher)
    artifacts = tmp_path / launcher
    artifacts.mkdir()
    probe = invocation(launcher, image, artifacts, ['tests/backend/native_capability_probe.py',
        '--library', LIBRARY, '--output-dir', '/artifacts/capability'])
    assert probe.returncode == 0, probe.stdout + probe.stderr
    results = []
    for number in (1, 2):
        result = invocation(launcher, image, artifacts, ['scripts/m51-native-ngspice.py',
            '--engine', 'external', '--source', '/workspace/tests/integration/fixtures/mixed_rc_feedback.vams',
            '--bridges', '/workspace/tests/integration/fixtures/mixed_rc_feedback.bridges.json',
            '--testbench', '/workspace/tests/integration/fixtures/mixed_rc_feedback.cir',
            '--until-tick', '4000000', '--library', LIBRARY,
            '--capability', '/artifacts/capability/capability.json', '--output-dir', f'/artifacts/run-{number}'])
        assert result.returncode == 0, result.stdout + result.stderr
        record = json.loads(result.stdout)
        assert record['engine'] == 'external' and record['status'] == 'completed'
        run = artifacts / f'run-{number}'
        experiment = json.loads((run / 'experiment.json').read_text())
        assert experiment['qualification'] == 'not established; reference execution only'
        assert (run / 'experiment-inputs/source.vams').read_bytes() == (
            ROOT / 'tests/integration/fixtures/mixed_rc_feedback.vams').read_bytes()
        results.append(json.loads((run / 'state.json').read_text()))
    assert results[0] == results[1]
