# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Retain capacity evidence even when a command fails or is interrupted."""
import importlib
import json
from pathlib import Path
import sys
import pytest

ROOT = Path(__file__).parents[2]


def measure():
    assert (ROOT / 'scripts/release/runner_measure.py').is_file(), 'capacity measurement runner is missing'
    return importlib.import_module('scripts.release.runner_measure')


@pytest.mark.parametrize('exit_code', [0, 7])
def test_records_capacity_for_success_and_failure(tmp_path, exit_code):
    output = tmp_path / 'measurement.json'
    command = [sys.executable, '-c', f'import time; time.sleep(0.08); raise SystemExit({exit_code})']
    result = measure().run_measured(command, output=output, interval_seconds=0.02,
                                    timeout_seconds=5, storage_paths=[tmp_path])
    report = json.loads(output.read_text())
    assert result == exit_code
    assert report['command_exit_code'] == exit_code
    assert report['argv'] == command
    assert len(report['samples']) >= 2
    assert report['elapsed_seconds'] > 0
    assert report['minimum_free_bytes'][str(tmp_path)] > 0
    assert report['samples'][0]['memory_available_bytes'] > 0
    assert report['status'] == ('passed' if exit_code == 0 else 'failed')


def test_timeout_retains_partial_measurements(tmp_path):
    output = tmp_path / 'timeout.json'
    result = measure().run_measured([sys.executable, '-c', 'import time; time.sleep(30)'],
                                    output=output, interval_seconds=0.02,
                                    timeout_seconds=0.08, storage_paths=[tmp_path])
    report = json.loads(output.read_text())
    assert result == 124
    assert report['timed_out']
    assert report['status'] == 'failed'
    assert report['samples']
    assert report['elapsed_seconds'] < 5


def test_measurement_failure_cannot_report_success(tmp_path):
    output = tmp_path / 'failure.json'
    marker = tmp_path / 'child-started'
    def fail_sampling(paths):
        raise OSError('capacity unavailable')
    result = measure().run_measured([sys.executable, '-c', f'from pathlib import Path; Path({str(marker)!r}).touch()'],
                                    output=output, interval_seconds=0.02,
                                    timeout_seconds=5, storage_paths=[tmp_path], sample=fail_sampling)
    report = json.loads(output.read_text())
    assert result != 0
    assert report['status'] == 'failed'
    assert 'capacity unavailable' in report['measurement_error']
    assert not marker.exists()


@pytest.mark.parametrize('interval,timeout', [(0, 5), (-1, 5), (float('nan'), 5),
                                            (1, float('inf')), (1, 0)])
def test_rejects_unbounded_or_invalid_measurement_intervals(tmp_path, interval, timeout):
    with pytest.raises(ValueError):
        measure().run_measured([sys.executable, '-c', 'pass'], output=tmp_path / 'invalid.json',
                                interval_seconds=interval, timeout_seconds=timeout,
                                storage_paths=[tmp_path])


def test_sampling_failure_stops_running_child_and_retains_evidence(tmp_path):
    module = measure()
    marker = tmp_path / 'started'
    def sample_until_child_starts(paths):
        if marker.exists():
            raise OSError('sample failed after child start')
        return module.sample_capacity(paths)
    output = tmp_path / 'partial.json'
    command = [sys.executable, '-c',
               f'from pathlib import Path; import time; Path({str(marker)!r}).touch(); time.sleep(30)']
    result = module.run_measured(command, output=output, interval_seconds=0.02,
                                 timeout_seconds=5, storage_paths=[tmp_path], sample=sample_until_child_starts)
    report = json.loads(output.read_text())
    assert result != 0
    assert report['samples']
    assert report['command_exit_code'] != 0
    assert 'sample failed after child start' in report['measurement_error']
