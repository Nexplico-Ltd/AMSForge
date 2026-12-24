# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Mandatory native ABI and compiled same-process discontinuity acceptance."""
import json
from pathlib import Path
import pytest
from tests.integration.cp_pll_containers import prepare


@pytest.mark.parametrize('launcher', ('docker', 'podman'))
def test_native_discontinuity_preserves_state_and_lifecycle(launcher, tmp_path):
    container = prepare(launcher, tmp_path)
    library = '/opt/amsforge/tools/ngspice-storage/lib/libngspice.so.0.0.12'
    commands = [
        ['PYTHONPATH=/workspace/src:/workspace', '/opt/amsforge/venv/bin/python', '-B', '/workspace/tests/backend/run_ngspice_discontinuity_native.py',
         '/artifacts/native.json', '--library', library],
        ['PYTHONPATH=/workspace/src:/workspace', '/opt/amsforge/venv/bin/python', '-B', '/workspace/tests/backend/run_ngspice_discontinuity_native.py',
         '/artifacts/background.json', '--library', library, '--background'],
        ['PYTHONPATH=/workspace/src:/workspace', '/opt/amsforge/venv/bin/python', '-B', '/workspace/tests/backend/run_ngspice_discontinuity_lifecycle.py',
         '/artifacts/lifecycle', '--library', library],
    ]
    for command in commands:
        result = container.command(command, entrypoint='env')
        (container.artifacts / (Path(command[4]).stem+'.log')).write_text(result.stdout+result.stderr)
        assert result.returncode == 0, result.stdout+result.stderr
    native = json.loads((container.artifacts/'native.json').read_text())
    assert all(native['checks'].values())
    assert native['coincident_next_step']['baseline'] == native['coincident_next_step']['notified']
    background = json.loads((container.artifacts/'background.json').read_text())
    assert all(background['checks'].values())
    assert background['checks']['background_running_rejected']
    assert background['coincident_next_step']['baseline'] == background['coincident_next_step']['notified']
    assert not any('AMSFORGE_DISCONTINUITY_OBSERVER' in m for m in native['messages'])
    lifecycle = json.loads((container.artifacts/'lifecycle/acceptance.json').read_text())
    assert lifecycle['status'] == 'passed'
    assert lifecycle['capability']['capability'] == 'external-discontinuity-v1'
    assert lifecycle['capability']['library_sha256'] == lifecycle['library_sha256']
    assert len(lifecycle['cases']) == 4
    assert lifecycle['history_restored']
    lifecycle.update(revision=container.revision, image=container.image,
                     image_id=container.identity, launcher=launcher, commands=commands)
    (container.artifacts/'acceptance.json').write_text(json.dumps(lifecycle, sort_keys=True, indent=2)+'\n')
