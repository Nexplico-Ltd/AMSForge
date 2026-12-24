# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Two-wheel regression comparison with Python in both arms."""
import json
from pathlib import Path

import pytest

from amsforge.performance.codec import dumps
from tests.performance.test_compare import MIB, mutate
from tests.performance.test_compare_rust import refresh, rust_bundle

CONFIG = 'scripts/performance/regression-adr031.json'
EXPECTED = {'before': 'b'*64, 'after': 'a'*64}
SIX = ('event-center', 'event-delay-100', 'event-compat-computed', 'mixed-center', 'mixed-probes-0', 'mixed-horizon-2000000')


def arm(path, digest):
    root = rust_bundle(path, config_path=CONFIG)
    (root/'loaded-code.json').write_bytes(dumps(dict(package_path='/tmp/x', sha256=digest)))
    return root


def pair(tmp_path):
    return arm(tmp_path/'before', EXPECTED['before']), arm(tmp_path/'after', EXPECTED['after'])


def compare(before, after):
    from scripts.performance.compare_regression import compare_regression
    return compare_regression(before, after, expected=EXPECTED)


def test_within_budget_passes(tmp_path):
    report = compare(*pair(tmp_path))
    assert report['status'] == 'success' and set(report['scenarios']) == set(SIX)
    assert all(row['wall']['ratio'] == 1 and row['passed'] for row in report['scenarios'].values())


def test_wall_regression_fails_with_ratio_reported(tmp_path):
    before, after = pair(tmp_path)
    mutate(after, lambda row: row['metrics']['wall_seconds'].update(value=106.0), all_ordinary=True, scenario='mixed-center')
    refresh(after)
    report = compare(before, after)
    row = report['scenarios']['mixed-center']
    assert report['status'] == 'failed' and row['passed'] is False and row['wall']['ratio'] == pytest.approx(1.06)


def test_rss_regression_fails(tmp_path):
    before, after = pair(tmp_path)
    mutate(after, lambda row: row['metrics']['sampled_tree_rss_bytes'].update(value=100.0*MIB), all_ordinary=True, scenario='event-center')
    refresh(after)
    assert compare(before, after)['scenarios']['event-center']['passed'] is False


def test_wrong_loaded_code_digest_raises(tmp_path):
    before, after = pair(tmp_path)
    (after/'loaded-code.json').write_bytes(dumps(dict(package_path='/tmp/x', sha256='c'*64)))
    with pytest.raises(ValueError):
        compare(before, after)


def test_missing_loaded_code_raises(tmp_path):
    before, after = pair(tmp_path)
    (before/'loaded-code.json').unlink()
    with pytest.raises(ValueError):
        compare(before, after)


def test_missing_scenario_raises(tmp_path):
    before, after = pair(tmp_path)
    path = after/'trials/mixed-center-ordinary-0/trial.json'
    path.unlink()
    with pytest.raises(ValueError):
        compare(before, after)


def test_failed_trial_raises(tmp_path):
    before, after = pair(tmp_path)
    path = after/'trials/event-center-ordinary-0/trial.json'
    row = json.loads(path.read_bytes())
    row['status'], row['exit_code'] = 'execution_failure', 1
    path.write_bytes(dumps(row))
    refresh(after)
    with pytest.raises(ValueError):
        compare(before, after)


def test_rust_policy_arm_raises(tmp_path):
    before, after = pair(tmp_path)
    env = json.loads((after/'environment.json').read_bytes())
    env['event_engine_policy'] = 'rust'
    (after/'environment.json').write_bytes(dumps(env))
    with pytest.raises(ValueError):
        compare(before, after)
