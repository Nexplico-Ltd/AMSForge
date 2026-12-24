# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Lifecycle diagnostics must distinguish usable evidence from process failure."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tracemalloc

import pytest
from tests.backend import run_ngspice_storage_probe as probe


@pytest.fixture(autouse=True)
def restore_memory_tracing():
    was_tracing=tracemalloc.is_tracing()
    yield
    if not was_tracing and tracemalloc.is_tracing():
        tracemalloc.stop()


def _rows(modes, *, leaked=False):
    rows = []
    for mode in modes:
        for stop in ((10, 20, 30) if mode == 'save-none' else (10,)):
            rows.append({
                'analysis': mode, 'requested_seconds': stop / 1e6,
                'observed_seconds': stop / 1e6, 'callback_count': stop * 100,
                'native_vector_length': 1 if mode == 'save-none' or leaked else 2,
                'rss_bytes': 1000000, 'python_traced_bytes': 1000,
            })
    rows[-1].update(native_time_values=[1e-5] if leaked else [0., 1e-5],
                    native_out_values=[1.] if leaked else [1., 1.])
    return rows


def _runner():
    function = getattr(probe, '_run_sequence', None)
    assert callable(function), 'structured process-failure reporting is missing'
    return function


def test_probe_rejects_json_followed_by_nonzero_exit(monkeypatch):
    stdout = json.dumps(_rows(('history',)))
    monkeypatch.setattr(probe.subprocess, 'run', lambda *a, **k:
                        subprocess.CompletedProcess([], -6, stdout, 'corrupted double-linked list'))
    result = _runner()(Path('probe.py'), '/lib.so', ('history',))
    assert result == {'status': 'nonzero_exit', 'returncode': -6,
                      'stdout': stdout, 'stderr': 'corrupted double-linked list',
                      'observations': []}


def test_probe_records_timeout(monkeypatch):
    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(args[0], 90, output=b'partial', stderr=b'diagnostic')
    monkeypatch.setattr(probe.subprocess, 'run', timeout)
    result = _runner()(Path('probe.py'), '/lib.so', ('history',))
    assert result == {'status': 'timeout', 'returncode': None, 'stdout': 'partial',
                      'stderr': 'diagnostic', 'observations': []}


def test_probe_rejects_invalid_json(monkeypatch):
    monkeypatch.setattr(probe.subprocess, 'run', lambda *a, **k:
                        subprocess.CompletedProcess([], 0, 'not JSON', ''))
    result = _runner()(Path('probe.py'), '/lib.so', ('history',))
    assert result['status'] == 'invalid_output'
    assert result['observations'] == []
    assert result['stdout'] == 'not JSON'


@pytest.mark.parametrize('change', ('empty', 'mode', 'nonfinite', 'negative_count', 'array'))
def test_probe_rejects_malformed_rows(monkeypatch, change):
    rows = _rows(('history',))
    if change == 'empty': rows = []
    elif change == 'mode': rows[0]['analysis'] = 'save-none'
    elif change == 'nonfinite': rows[0]['observed_seconds'] = float('nan')
    elif change == 'negative_count': rows[0]['callback_count'] = -1
    elif change == 'array': rows[0]['native_out_values'] = [float('inf')]
    monkeypatch.setattr(probe.subprocess, 'run', lambda *a, **k:
                        subprocess.CompletedProcess([], 0, json.dumps(rows), ''))
    result = _runner()(Path('probe.py'), '/lib.so', ('history',))
    assert result['status'] == 'invalid_output'
    assert result['observations'] == []


def _parent_fixture(tmp_path, monkeypatch, *, stock_failed=False, candidate_failed=False):
    stock = tmp_path / 'stock.so'; stock.write_bytes(b'stock')
    candidate = tmp_path / 'candidate.so'; candidate.write_bytes(b'candidate')
    lock = json.loads((Path(probe.__file__).resolve().parents[2] / 'docker/ngspice/source.json').read_text())
    manifest = {key: lock[key] for key in ('schema_version', 'capability', 'upstream_revision',
                'source_archive_sha256', 'patch_sha256', 'configure_args')}
    manifest['library_sha256'] = hashlib.sha256(candidate.read_bytes()).hexdigest()
    Path(str(candidate) + '.storage.json').write_text(json.dumps(manifest))
    output = tmp_path / 'report.json'
    monkeypatch.setattr(sys, 'argv', ['probe', str(output), '--stock', str(stock),
                                    '--candidate', str(candidate)])
    def run(command, **kwargs):
        modes = tuple(command[-1].split(','))
        is_stock = command[-2] == str(stock)
        failed = stock_failed if is_stock else candidate_failed and len(modes) == 3
        rows = _rows(modes, leaked=is_stock)
        return subprocess.CompletedProcess(command, -6 if failed else 0, json.dumps(rows),
                                           'heap corruption' if failed else '')
    monkeypatch.setattr(probe.subprocess, 'run', run)
    return output


def test_candidate_runs_after_stock_failure(tmp_path, monkeypatch):
    output = _parent_fixture(tmp_path, monkeypatch, stock_failed=True)
    try:
        probe.main()
    except Exception as exc:
        pytest.fail(f'stock failure prevented candidate evidence: {exc}')
    report = json.loads(output.read_text())
    assert report['stock_result']['status'] == 'nonzero_exit'
    assert not report['stock_leaks_save_none']
    assert len(report['candidate_results']) == 3
    assert all(result['status'] == 'passed' for result in report['candidate_results'])
    assert report['candidate_lifecycle_passed']


def test_candidate_failure_is_not_success(tmp_path, monkeypatch):
    output = _parent_fixture(tmp_path, monkeypatch, candidate_failed=True)
    try:
        probe.main()
    except (Exception, SystemExit):
        pass
    assert output.exists(), 'candidate failure evidence must be published before exit'
    report = json.loads(output.read_text())
    assert not report['candidate_lifecycle_passed']
    assert len(report['candidate_results']) == 3
    assert report['candidate_results'][0]['status'] == 'nonzero_exit'
    with pytest.raises(SystemExit) as exited:
        probe.main()
    assert exited.value.code != 0
