# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from dataclasses import replace
import math

import pytest

from amsforge.performance.model import Metric, TrialRecord


def trial(number, value, **kwargs):
    return TrialRecord(f'one-{number}', 'event', 'ordinary', number, False, 'success', 0,
        {'wall_seconds': Metric(value, 'seconds', 'monotonic', 'CLI', 'available')},
        {'launcher': 'host', 'environment_id': 'one', 'required_repetitions': 5}, {}, **kwargs)


def test_distribution_values():
    from amsforge.performance.report import summarize
    data = summarize(tuple(trial(i, i+1) for i in range(5)))
    stats = data['groups'][0]['metrics']['wall_seconds']['distribution']
    assert stats == dict(count=5, samples=[1,2,3,4,5], minimum=1, maximum=5, median=3, q1=2, q3=4)
    assert data['status'] == 'success'


def test_failure_and_warmup_excluded():
    from amsforge.performance.report import summarize
    rows = (trial(0, 1), replace(trial(1, 100), warmup=True), replace(trial(2, 1000), status='timeout'))
    data = summarize(rows)
    assert data['status'] == 'failed'
    assert data['groups'][0]['metrics']['wall_seconds']['distribution']['samples'] == [1]
    assert len(data['trials']) == 3


def test_partial_metrics_not_zero_filled():
    from amsforge.performance.report import summarize
    missing = Metric(None, 'seconds', 'monotonic', 'CLI', 'unavailable', 'not seen')
    data = summarize((trial(0, 2), replace(trial(1, 0), metrics={'wall_seconds': missing})))
    assert data['groups'][0]['metrics']['wall_seconds']['distribution']['samples'] == [2]


def test_launchers_not_pooled():
    from amsforge.performance.report import summarize
    one = trial(0, 2)
    two = replace(trial(1, 3), provenance=one.provenance | {'launcher': 'podman'})
    assert len(summarize((one, two))['groups']) == 2


def test_size_excludes_telemetry(tmp_path):
    from amsforge.performance.report import simulation_size
    (tmp_path/'simulation').mkdir()
    (tmp_path/'simulation'/'state.json').write_bytes(b'1234')
    (tmp_path/'profile.pstats').write_bytes(b'123456789')
    assert simulation_size(tmp_path/'simulation') == 4


def test_nonfinite_rejected():
    from amsforge.performance.report import summarize
    with pytest.raises(ValueError):
        summarize((trial(0, math.inf),))


def test_report_reproducible():
    from amsforge.performance.report import summarize, render_markdown
    data = summarize((trial(0, 2),))
    assert render_markdown(data) == render_markdown(data)
    assert 'pure solver' in render_markdown(data)
    assert data['groups'][0]['metrics']['wall_seconds']['distribution']['q1'] == 2


def test_provenance_does_not_dump_secrets(tmp_path, monkeypatch):
    from scripts.performance.provenance import collect_provenance
    monkeypatch.setenv('SECRET_ACCESS_TOKEN', 'private')
    monkeypatch.setenv('OMP_NUM_THREADS', '1')
    data = collect_provenance(tmp_path)
    assert 'private' not in str(data)
    assert data['threads']['OMP_NUM_THREADS'] == '1'
    assert data['python']
    assert data['clock_ticks_per_second'] > 0
    assert data['memory_page_bytes'] > 0


def test_provenance_without_git_uses_pinned_image_identity(tmp_path, monkeypatch):
    from scripts.performance.provenance import collect_provenance
    monkeypatch.setenv('PATH', '')
    monkeypatch.setenv('AMSFORGE_REVISION', 'a'*40)
    monkeypatch.setenv('AMSFORGE_SOURCE_DIRTY_STATE', 'clean')
    data = collect_provenance(tmp_path)
    assert data['revision'] == 'a'*40
    assert data['dirty'] is False
    assert data['benchmark_sources']['scripts/performance/runner.py']
