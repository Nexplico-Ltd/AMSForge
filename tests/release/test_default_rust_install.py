# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""The separately installed native package supplies the event-only default."""
import json
import os
from pathlib import Path
import subprocess

import pytest

from tests.release.test_package_smoke import _install_checkout_copy


def test_installed_default_matches_explicit_python(tmp_path):
    runtime_wheel = os.environ.get('AMSFORGE_RUST_RUNTIME_WHEEL')
    if runtime_wheel is None:
        pytest.skip('matching optional runtime wheel is not configured')
    python, _, _ = _install_checkout_copy(tmp_path / 'build')
    subprocess.run([str(python), '-m', 'pip', 'install', '--no-index', '--no-deps', '--force-reinstall',
                    str(Path(runtime_wheel).resolve())], check=True, capture_output=True, text=True)
    workspace = tmp_path / 'outside'; workspace.mkdir()
    source = workspace / 'model.vams'
    source.write_text('module m; integer x; initial begin x=0; x<=1; #1 x=2; end endmodule')
    environment = dict(os.environ)
    environment.pop('PYTHONPATH', None)
    for label, options in (('default', []), ('python', ['--event-engine', 'python'])):
        result = subprocess.run([str(python.parent / 'amsforge'), 'simulate', str(source),
                                 *options, '--output-dir', str(workspace / label)],
                                cwd=workspace, env=environment, capture_output=True, text=True)
        assert result.returncode == 0, result.stderr
    native = workspace / 'default'
    reference = workspace / 'python'
    assert json.loads((native / 'manifest.json').read_text())['event_engine']['engine'] == 'rust'
    assert 'event_engine' not in json.loads((reference / 'manifest.json').read_text())
    for name in ('model.ir.json', 'state.json', 'events.ndjson', 'assignments.ndjson'):
        assert (native / name).read_bytes() == (reference / name).read_bytes(), name
