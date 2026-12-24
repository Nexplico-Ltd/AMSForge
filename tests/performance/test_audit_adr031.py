# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""The audit independently re-checks a finished ADR-031 evidence tree."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
import subprocess
from pathlib import Path

import pytest

from amsforge.performance.codec import dumps
from scripts.performance import qualify_rust as q
from scripts.performance.qualify_adr031 import ENGINE_ARMS, PLAN, REGRESSION_ARMS
from tests.performance.test_compare import bundle

CONFIG = dict(schema_version='1.0', warmups=1, repetitions=3, sample_interval_seconds=0.01, timeout_seconds=300,
              scenarios=[dict(id='event-center', family='event', horizon=20000, delay=10, probes=1)])


def git(repo, *args):
    return subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.com', '-C', str(repo), *args],
                          check=True, capture_output=True, text=True).stdout.strip()


def build(tmp_path):
    repo = tmp_path/'repo'
    (repo/'scripts/performance').mkdir(parents=True)
    git(repo, 'init', '-q')
    for _, config in PLAN:
        (repo/'scripts/performance'/config).write_text(json.dumps(CONFIG))
    git(repo, 'add', '-A'); git(repo, 'commit', '-q', '-m', 'freeze')
    revision = git(repo, 'rev-parse', 'HEAD')
    root = tmp_path/'evidence'
    for role in ('before', 'after'):
        (root/'wheels'/role).mkdir(parents=True)
        (root/'wheels'/role/f'{role}.whl').write_bytes(role.encode())
    (root/'probes').mkdir()
    executions = []
    for name, config in PLAN:
        (root/name).mkdir()
        for arm in (REGRESSION_ARMS if name == 'regression' else ENGINE_ARMS):
            bundle(root/name/arm['label'], config_path=repo/'scripts/performance'/config)
        for when in ('before', 'after'):
            (root/'probes'/f'{name}-{when}.json').write_text('{}')
        executions.append(dict(name=name, config='scripts/performance/'+config, exit_code=0, cleanup=dict(status='complete'),
                               started_at=(datetime.now(timezone.utc)+timedelta(minutes=5)).isoformat()))
    (root/'execution.json').write_text(json.dumps(dict(status='executed', revision=revision, executions=executions)))
    (root/'freeze.json').write_text(json.dumps(dict(revision=revision, wheels={r: dict(sha256=hashlib.sha256(r.encode()).hexdigest()) for r in ('before', 'after')})))
    (root/'sha256.json').write_text(json.dumps(q.hash_evidence(root)))
    return root, repo


def run(root, repo):
    from scripts.performance.audit_adr031 import audit
    return audit(root, repo=repo)


def reseal(root):
    (root/'sha256.json').write_text(json.dumps(q.hash_evidence(root)))


def failed(report):
    return sorted(name for name, check in report['checks'].items() if not check['passed'])


def test_clean_evidence_passes(tmp_path):
    root, repo = build(tmp_path)
    report = run(root, repo)
    assert report['status'] == 'passed' and failed(report) == []


def test_modified_file_breaks_the_inventory(tmp_path):
    root, repo = build(tmp_path)
    (root/'probes/baseline-before.json').write_text('{"changed": 1}')
    assert failed(run(root, repo)) == ['inventory']


def test_nonzero_exit_fails(tmp_path):
    root, repo = build(tmp_path)
    data = json.loads((root/'execution.json').read_text())
    data['executions'][1]['exit_code'] = 1
    (root/'execution.json').write_text(json.dumps(data)); reseal(root)
    assert 'executions' in failed(run(root, repo))


def test_incomplete_schedule_fails(tmp_path):
    root, repo = build(tmp_path)
    path = root/'baseline/candidate/summary.json'
    summary = json.loads(path.read_text())
    summary['trials'] = summary['trials'][:-1]
    path.write_bytes(dumps(summary)); reseal(root)
    assert 'schedule' in failed(run(root, repo))


def test_failed_trial_fails(tmp_path):
    root, repo = build(tmp_path)
    path = root/'baseline/control/summary.json'
    summary = json.loads(path.read_text())
    summary['trials'][0]['status'] = 'execution_failure'
    path.write_bytes(dumps(summary)); reseal(root)
    assert 'schedule' in failed(run(root, repo))


def test_summary_row_must_match_original_trial_file(tmp_path):
    root, repo = build(tmp_path)
    path = root/'regression/after/summary.json'
    summary = json.loads(path.read_text())
    summary['trials'][0]['metrics']['wall_seconds']['value'] += 1
    path.write_bytes(dumps(summary)); reseal(root)
    assert 'schedule' in failed(run(root, repo))


def test_retained_private_stage_fails(tmp_path):
    root, repo = build(tmp_path)
    (root/'baseline/.control.performance-abc').mkdir()
    reseal(root)
    assert 'schedule' in failed(run(root, repo))


@pytest.mark.parametrize('mutation', ['revision', 'wheel'])
def test_freeze_mismatch_fails(tmp_path, mutation):
    root, repo = build(tmp_path)
    data = json.loads((root/'freeze.json').read_text())
    if mutation == 'revision':
        data['revision'] = '0'*40
    else:
        data['wheels']['after']['sha256'] = '0'*64
    (root/'freeze.json').write_text(json.dumps(data)); reseal(root)
    assert 'freeze' in failed(run(root, repo))


def test_missing_probe_fails(tmp_path):
    root, repo = build(tmp_path)
    (root/'probes/regression-after.json').unlink(); reseal(root)
    assert 'probes' in failed(run(root, repo))


def test_execution_before_the_freeze_commit_fails(tmp_path):
    root, repo = build(tmp_path)
    data = json.loads((root/'execution.json').read_text())
    data['executions'][0]['started_at'] = '2000-01-01T00:00:00+00:00'
    (root/'execution.json').write_text(json.dumps(data)); reseal(root)
    assert 'freeze' in failed(run(root, repo))


def test_resolved_configuration_must_match_the_frozen_file(tmp_path):
    root, repo = build(tmp_path)
    path = root/'event-compat/control/resolved-config.json'
    data = json.loads(path.read_text())
    data['repetitions'] = 5
    path.write_bytes(dumps(data)); reseal(root)
    assert 'configuration' in failed(run(root, repo))
