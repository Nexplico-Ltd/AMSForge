# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Default mixed execution owns a native prepared worker with no fallback."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from amsforge.cli import main
from amsforge.bridges.config import parse_bridge_config
from amsforge.project import load_project
from amsforge.project_commands import run_project_simulation
from tests.integration.test_project_cli import mixed_fixture


@pytest.mark.parametrize('interface', ['cli', 'api'])
def test_default_missing_native_fails_without_reference_or_publication(tmp_path, monkeypatch, capsys, interface):
    import amsforge.project_commands as commands
    import amsforge.runtime.rust_core.native_worker as native
    project, config, deck = mixed_fixture(tmp_path)
    output = tmp_path / 'output'
    def unavailable():
        raise ValueError('Native co-simulation worker is unavailable')
    def forbidden(*args, **kwargs):
        pytest.fail('reference worker or analog tools were started')
    monkeypatch.setattr(native, 'resolve_executable', unavailable)
    monkeypatch.setattr(commands, 'supervise_job', forbidden)
    monkeypatch.setattr(commands, '_compile_openvaf', forbidden)
    if interface == 'cli':
        assert main(['simulate', '--project', str(project), '--bridges', str(config),
            '--testbench', str(deck), '--until-tick', '1000', '--output-dir', str(output)]) == 1
        assert 'Native co-simulation worker is unavailable' in capsys.readouterr().err
    else:
        with pytest.raises(ValueError, match='Native co-simulation worker is unavailable'):
            run_project_simulation(load_project(project), parse_bridge_config(config.read_text(),str(config)),
                output, until_tick=1000, config_bytes=config.read_bytes(), deck_bytes=deck.read_bytes())
    assert not output.exists()
    assert not list(tmp_path.glob('.output.amsforge-*'))


@pytest.mark.parametrize('options', [{}, {'event_engine':'rust'}, {'cosim_backend':'rust-native'}])
def test_native_implicit_and_explicit_routes_use_prepared_bundle(tmp_path, monkeypatch, options):
    import amsforge.project_commands as commands
    import amsforge.runtime.rust_core.native_worker as native
    project, config, deck = mixed_fixture(tmp_path)
    executable = tmp_path / 'native-worker'
    selected = SimpleNamespace(executable=executable, engine={}, build={})
    monkeypatch.setattr(native, 'resolve_executable', lambda: executable)
    monkeypatch.setattr(native, 'snapshot_before_deadline', lambda *a, **kw: selected)
    def supervise(argv, private, deadline, reserve):
        assert argv[0] == str(executable)
        bundle = Path(argv[argv.index('--bundle')+1])
        assert json.loads(bundle.read_text())['kind'] == 'amsforge-prepared-mixed'
        raise RuntimeError('native prepared route observed')
    monkeypatch.setattr(commands, 'supervise_job', supervise)
    with pytest.raises(RuntimeError, match='native prepared route observed'):
        run_project_simulation(load_project(project), parse_bridge_config(config.read_text(),str(config)),
            tmp_path/'output', until_tick=1000, config_bytes=config.read_bytes(), deck_bytes=deck.read_bytes(), **options)
    assert not (tmp_path/'output').exists()
    assert not list(tmp_path.glob('.output.amsforge-*'))


def test_cli_describes_native_default_and_frozen_reference(capsys):
    assert main(['simulate','--help']) == 0
    help_text = ' '.join(capsys.readouterr().out.split())
    assert 'default: rust-native' in help_text
    assert 'frozen reference' in help_text


@pytest.mark.parametrize('interface', ['cli', 'api'])
def test_installed_default_native_handles_compiler_failure(tmp_path, monkeypatch, capsys, interface):
    """Run the installed worker; a controlled compiler failure needs no analog tools."""
    import os
    import shutil
    import amsforge.project_commands as commands
    from amsforge.runtime.rust_core.native_worker import resolve_executable
    configured = os.environ.get('AMSFORGE_NATIVE_COSIM_WORKER') or shutil.which('amsforge-cosim-worker')
    if not configured:
        if os.environ.get('AMSFORGE_REQUIRE_NATIVE_WORKER') == '1':
            pytest.fail('required default native worker is not installed')
        pytest.skip('installed native worker is not configured')
    executable = resolve_executable()
    tools = tmp_path/'tools'; tools.mkdir()
    marker = tmp_path/'compiler-started'
    compiler = tools/'openvaf'
    compiler.write_text('#!/bin/sh\n: > "$AMSFORGE_TEST_COMPILER_MARKER"\nexit 42\n')
    compiler.chmod(0o755)
    monkeypatch.setenv('PATH',str(tools)+os.pathsep+os.environ.get('PATH',''))
    monkeypatch.setenv('AMSFORGE_TEST_COMPILER_MARKER',str(marker))
    original = commands.supervise_job
    launches = []
    def supervise(argv, *args, **kwargs):
        assert Path(argv[0]) == executable
        assert argv[1] == 'run'
        launches.append(argv)
        return original(argv, *args, **kwargs)
    monkeypatch.setattr(commands,'supervise_job',supervise)
    project, config, deck = mixed_fixture(tmp_path)
    output = tmp_path/'output'
    if interface == 'cli':
        assert main(['simulate','--project',str(project),'--bridges',str(config),
            '--testbench',str(deck),'--until-tick','1000','--output-dir',str(output)]) == 1
        assert 'compiler failed' in capsys.readouterr().err
    else:
        with pytest.raises(ValueError,match='compiler failed'):
            run_project_simulation(load_project(project),parse_bridge_config(config.read_text(),str(config)),
                output,until_tick=1000,config_bytes=config.read_bytes(),deck_bytes=deck.read_bytes())
    assert len(launches) == 1 and marker.is_file()
    assert not output.exists() and not list(tmp_path.glob('.output.amsforge-*'))
