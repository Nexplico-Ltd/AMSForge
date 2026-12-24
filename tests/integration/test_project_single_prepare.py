# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Event-only project simulation prepares the project once."""

from pathlib import Path

import amsforge.project_commands as commands
from amsforge.project import load_project
from amsforge.project_commands import run_project_simulation
from tests.integration.test_project_cli import fixture


def _count_builds(monkeypatch):
    calls = []
    original = commands.build_project_ir

    def counted(*args, **kwargs):
        calls.append(1)
        return original(*args, **kwargs)

    monkeypatch.setattr(commands, 'build_project_ir', counted)
    return calls


def _tree(root: Path):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob('*')) if p.is_file()}


def test_event_only_supervised_run_builds_ir_once(tmp_path, monkeypatch):
    project = load_project(fixture(tmp_path))
    calls = _count_builds(monkeypatch)
    run_project_simulation(project, None, tmp_path / 'out', until_tick=None, event_engine='python')
    assert len(calls) == 1


def test_prepared_argument_matches_default_preparation(tmp_path):
    project = load_project(fixture(tmp_path))
    commands._run_project_simulation_in_process(project, None, tmp_path / 'default', until_tick=None, event_engine='python')
    commands._run_project_simulation_in_process(project, None, tmp_path / 'reused', until_tick=None, event_engine='python',
                                                prepared=commands._prepared(project, None))
    default, reused = _tree(tmp_path / 'default'), _tree(tmp_path / 'reused')
    assert default.keys() == reused.keys()
    for name in default:
        if name != 'manifest.json':
            assert default[name] == reused[name], name


def test_event_run_syncs_all_sinks_concurrently_before_publish(tmp_path, monkeypatch):
    import os
    import threading
    project = load_project(fixture(tmp_path))
    events = []
    barrier = threading.Barrier(2, timeout=5)
    real_fsync, real_publish = os.fsync, commands._publish_new_directory
    def fsync(fd):
        barrier.wait()
        events.append('fsync')
        return real_fsync(fd)
    def publish(*args):
        events.append('publish')
        return real_publish(*args)
    monkeypatch.setattr(os, 'fsync', fsync)
    monkeypatch.setattr(commands, '_publish_new_directory', publish)
    run_project_simulation(project, None, tmp_path / 'out', until_tick=None, event_engine='python')
    assert events == ['fsync', 'fsync', 'publish']


def test_failed_sync_publishes_nothing_and_cleans_stage(tmp_path, monkeypatch):
    import os
    import pytest
    project = load_project(fixture(tmp_path))
    def fsync(fd):raise OSError(5, 'injected sync failure')
    monkeypatch.setattr(os, 'fsync', fsync)
    with pytest.raises(OSError, match='injected'):
        run_project_simulation(project, None, tmp_path / 'out', until_tick=None, event_engine='python')
    assert not (tmp_path / 'out').exists() and not list(tmp_path.glob('.out.amsforge-*'))
