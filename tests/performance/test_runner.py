# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import json
import os
from pathlib import Path
import signal
import sys

import pytest

from amsforge.performance.codec import dumps
from amsforge.performance.model import BenchmarkConfig, Scenario


def configuration(path, *, repetitions=1):
    path.write_bytes(dumps(dict(schema_version='1.0', warmups=0, repetitions=repetitions,
        scenarios=[dict(id='event', family='event', horizon=10, delay=10, probes=0)])))


def test_fresh_process_per_trial(tmp_path):
    from scripts.performance.runner import main
    config = tmp_path/'config.json'; configuration(config, repetitions=2)
    assert main(['--config', str(config), '--output-dir', str(tmp_path/'report')]) == 0
    summary = json.loads((tmp_path/'report/summary.json').read_text())
    assert len({r['provenance']['process_id'] for r in summary['trials']}) == 4
    ordinary = next(g for g in summary['groups'] if g['mode'] == 'ordinary')
    assert ordinary['successful_samples'] == 2
    assert len(ordinary['metrics']['wall_seconds']['distribution']['samples']) == 2
    assert (tmp_path/'report/trials/event-profiled-0/telemetry/profile.pstats').is_file()


def test_preparation_excluded_from_clock(tmp_path, monkeypatch):
    from scripts.performance import runner
    from scripts.performance.workloads import materialize
    inputs = tmp_path/'inputs'; materialize(Scenario('event', 'event', 10, 10, 0), inputs)
    original = runner.materialize
    def refuse(*args):
        raise AssertionError('prepared inputs must not be recreated in a trial')
    monkeypatch.setattr(runner, 'materialize', refuse)
    result = runner.run_trial(Scenario('event', 'event', 10, 10, 0), 'ordinary', 0, False,
                              tmp_path/'trial', inputs=inputs)
    assert result.status == 'success'


def test_nonzero_trial_retained_without_retry(tmp_path):
    from scripts.performance.runner import run_trial
    from scripts.performance.workloads import materialize
    scenario = Scenario('event', 'event', 10, 10, 0)
    inputs = tmp_path/'inputs'; materialize(scenario, inputs)
    (inputs/'source.vams').write_text('module unsupported; initial $random(); endmodule')
    result = run_trial(scenario, 'ordinary', 0, False, tmp_path/'trial', inputs=inputs)
    assert result.status == 'execution_failure'
    assert result.exit_code != 0
    assert (tmp_path/'trial/trial.json').is_file()
    assert not (tmp_path/'trial/simulation').exists()


def test_missing_tool_fails_required_case(tmp_path):
    from scripts.performance.runner import execute
    with pytest.raises(FileNotFoundError):
        execute(['/no/such/executable'], tmp_path, timeout=1, interval=.01)


def test_timeout_cleans_separate_sessions(tmp_path):
    from scripts.performance.runner import execute
    script = Path(__file__).with_name('resource_child.py')
    result = execute([sys.executable, str(script), str(tmp_path/'child.pid')], tmp_path, timeout=.3, interval=.01)
    assert result['timed_out']
    assert result['cleanup_verified']
    pid = int((tmp_path/'child.pid').read_text())
    from amsforge.performance.resources import sample_procfs
    assert pid not in {r.identity.pid for r in sample_procfs()}


def test_cancel_no_orphans(tmp_path, monkeypatch):
    from scripts.performance import runner
    original = runner.sample_procfs
    called = 0
    def interrupt():
        nonlocal called
        called += 1
        if called == 3:
            raise KeyboardInterrupt()
        return original()
    monkeypatch.setattr(runner, 'sample_procfs', interrupt)
    result = runner.execute([sys.executable, '-c', 'import time; time.sleep(10)'], tmp_path, timeout=10, interval=.01)
    assert result['cancelled'] and result['cleanup_verified']


def test_cleanup_failure_retains_private_diagnostics(tmp_path, monkeypatch):
    from scripts.performance import runner
    config = tmp_path/'config.json'; configuration(config)
    def fail(*args, **kwargs):
        raise runner.CleanupError('cleanup unverified')
    monkeypatch.setattr(runner, 'run_trial', fail)
    assert runner.main(['--config',str(config),'--output-dir',str(tmp_path/'report')]) == 1
    assert not (tmp_path/'report').exists()
    assert list(tmp_path.glob('.report.performance-*'))


def test_destination_race_preserves_other_writer(tmp_path, monkeypatch):
    from scripts.performance import runner
    config = tmp_path/'config.json'; configuration(config)
    target = tmp_path/'report'
    publish = runner._publish_new_directory
    def race(stage, destination):
        destination.mkdir()
        (destination/'sentinel').write_text('preserve')
        publish(stage, destination)
    monkeypatch.setattr(runner, '_publish_new_directory', race)
    assert runner.main(['--config',str(config),'--output-dir',str(target)]) == 1
    assert (target/'sentinel').read_text() == 'preserve'


def test_empty_or_invalid_config_runs_nothing(tmp_path):
    from scripts.performance.runner import main
    config = tmp_path/'config.json'; config.write_text('{}')
    assert main(['--config',str(config),'--output-dir',str(tmp_path/'report')]) == 2
    assert not list(tmp_path.glob('.report.performance-*'))


def test_telemetry_corruption_is_failure(tmp_path, monkeypatch):
    from scripts.performance import runner
    execute = runner.execute
    def corrupt(argv, directory, **kwargs):
        outcome = execute(argv, directory, **kwargs)
        (directory/'telemetry/metrics.json').write_text('{}')
        return outcome
    monkeypatch.setattr(runner, 'execute', corrupt)
    result = runner.run_trial(Scenario('event', 'event', 10, 10, 0), 'instrumented', 0, False, tmp_path/'trial')
    assert result.status == 'measurement_failure'
    assert 'digest' in result.artifacts['diagnostic']


def test_sigterm_cancels_and_cleans_detached_descendant(tmp_path):
    import subprocess
    import time
    from amsforge.performance.resources import sample_procfs
    script = Path(__file__).with_name('resource_child.py').resolve()
    code = ('import sys,json; from pathlib import Path; from scripts.performance.runner import execute; '
            'r=execute([sys.executable,sys.argv[1],sys.argv[2]],Path(sys.argv[3]),timeout=15,interval=.01); '
            'print(json.dumps({"cancelled":r["cancelled"],"cleanup_verified":r["cleanup_verified"]}))')
    with subprocess.Popen([sys.executable, '-c', code, str(script), str(tmp_path/'child.pid'), str(tmp_path)],
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE) as process:
        deadline = time.monotonic()+10
        while not (tmp_path/'child.pid').exists() and time.monotonic() < deadline:
            time.sleep(.01)
        assert (tmp_path/'child.pid').is_file()
        process.terminate()
        stdout, stderr = process.communicate(timeout=5)
        assert process.returncode == 0, stderr
        assert json.loads(stdout) == {'cancelled':True, 'cleanup_verified':True}
    pid = int((tmp_path/'child.pid').read_text())
    assert pid not in {r.identity.pid for r in sample_procfs()}


def test_cancel_before_first_snapshot_cleans_detached_child(tmp_path, monkeypatch):
    import time
    from scripts.performance import runner
    from amsforge.performance.resources import sample_procfs
    original = runner.sample_procfs
    child_file = tmp_path/'child.pid'
    first = True
    def interrupt_first_snapshot():
        nonlocal first
        if first:
            first = False
            deadline = time.monotonic()+5
            while not child_file.exists() and time.monotonic()<deadline:
                time.sleep(.001)
            assert child_file.exists()
            raise KeyboardInterrupt()
        return original()
    monkeypatch.setattr(runner, 'sample_procfs', interrupt_first_snapshot)
    script = Path(__file__).with_name('resource_child.py')
    try:
        result = runner.execute([sys.executable, str(script), str(child_file)], tmp_path, timeout=10, interval=.01)
        assert result['cancelled'] and result['cleanup_verified']
        pid = int(child_file.read_text())
        assert pid not in {r.identity.pid for r in sample_procfs()}
    finally:
        if child_file.exists():
            try: os.kill(int(child_file.read_text()), signal.SIGKILL)
            except ProcessLookupError: pass
