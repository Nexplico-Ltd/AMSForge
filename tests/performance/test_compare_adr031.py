# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""ADR-031 engine comparison: event gates unchanged, mixed wall reported but not gated."""
import json
from pathlib import Path

import pytest

from amsforge.performance.codec import dumps
from tests.performance.test_compare import MIB, mutate
from tests.performance.test_compare_rust import refresh, rust_bundle

OLD = 'scripts/performance/baseline.json'
BASELINE = 'scripts/performance/baseline-adr031.json'
COMPAT = 'scripts/performance/event-compat-adr031.json'


def matrix(path, *, candidate=False, config=OLD):
    root = rust_bundle(path, candidate=candidate, config_path=config)
    for trial in (root/'trials').glob('*/trial.json'):
        scenario = json.loads(trial.read_bytes())['scenario_id']
        (trial.parent/'simulation/events.ndjson').write_text(f'events of {scenario}\n')
    return root


def pair(tmp_path, config=OLD):
    return matrix(tmp_path/'a', config=config), matrix(tmp_path/'b', candidate=True, config=config)


def test_event_verdict_matches_compare_rust(tmp_path):
    from scripts.performance import compare_adr031, compare_rust
    a, b = pair(tmp_path)
    new = compare_adr031.compare_runs(a, b, config=Path(OLD))
    old = compare_rust.compare_runs(a, b)
    assert new['status'] == old['status'] == 'success'
    for name, row in old['scenarios'].items():
        if name.startswith('event-'):
            assert (new['scenarios'][name]['passed'], new['scenarios'][name]['wall']['ratio'],
                    new['scenarios'][name]['wall']['target_pass']) == (row['passed'], row['wall']['ratio'], row['wall']['target_pass'])
            assert new['scenarios'][name]['gated_wall'] is True and new['scenarios'][name]['output_identity'] is True
    mutate(b, lambda row: row['metrics']['wall_seconds'].update(value=80.0001), all_ordinary=True, scenario='event-delay-1')
    refresh(b)
    assert compare_adr031.compare_runs(a, b, config=Path(OLD))['status'] == 'failed'


def test_mixed_wall_miss_is_reported_not_gated(tmp_path):
    from scripts.performance import compare_adr031, compare_rust
    a, b = pair(tmp_path)
    mutate(b, lambda row: row['metrics']['wall_seconds'].update(value=150.0), all_ordinary=True, scenario='mixed-center')
    refresh(b)
    assert compare_rust.compare_runs(a, b)['status'] == 'failed'
    report = compare_adr031.compare_runs(a, b, config=Path(OLD))
    row = report['scenarios']['mixed-center']
    assert report['status'] == 'success' and row['passed'] is True and row['gated_wall'] is False
    assert row['wall']['ratio'] == pytest.approx(1.5) and row['pair_ratio_median'] == pytest.approx(1.5)
    assert len(row['pair_ratios']) == 5


def test_mixed_rss_miss_fails(tmp_path):
    from scripts.performance import compare_adr031
    a, b = pair(tmp_path)
    mutate(b, lambda row: row['metrics']['sampled_tree_rss_bytes'].update(value=1000.0*MIB), all_ordinary=True, scenario='mixed-center')
    refresh(b)
    report = compare_adr031.compare_runs(a, b, config=Path(OLD))
    assert report['status'] == 'failed' and report['scenarios']['mixed-center']['passed'] is False


def test_mixed_engine_evidence_mismatch_raises(tmp_path):
    from scripts.performance import compare_adr031
    a, b = pair(tmp_path)
    path = b/'trials/mixed-center-ordinary-0/trial.json'
    row = json.loads(path.read_bytes())
    row['provenance']['event_engine'] = dict(requested='rust', resolved='rust', actual='rust')
    path.write_bytes(dumps(row))
    refresh(b)
    with pytest.raises(ValueError):
        compare_adr031.compare_runs(a, b, config=Path(OLD))


@pytest.mark.parametrize('scenario', ['mixed-center', 'event-center'])
def test_output_identity_mismatch_fails(tmp_path, scenario):
    from scripts.performance import compare_adr031
    a, b = pair(tmp_path)
    (b/f'trials/{scenario}-ordinary-0/simulation/events.ndjson').write_text('different\n')
    report = compare_adr031.compare_runs(a, b, config=Path(OLD))
    assert report['status'] == 'failed' and report['scenarios'][scenario]['output_identity'] is False


def test_missing_events_artifact_is_not_a_match(tmp_path):
    from scripts.performance import compare_adr031
    a, b = pair(tmp_path)
    for root in (a, b):
        (root/'trials/event-center-ordinary-0/simulation/events.ndjson').unlink()
    assert compare_adr031.compare_runs(a, b, config=Path(OLD))['scenarios']['event-center']['output_identity'] is False


def test_dense_targets_only_for_the_two_primary_scenarios(tmp_path):
    from scripts.performance import compare_adr031
    (tmp_path/'baseline').mkdir()
    a, b = pair(tmp_path/'baseline', config=BASELINE)
    report = compare_adr031.compare_runs(a, b, config=Path(BASELINE))
    assert report['scenarios']['event-delay-1']['wall']['target_limit'] is not None
    assert report['scenarios']['event-center']['wall']['target_limit'] is None
    (tmp_path/'compat').mkdir()
    a, b = pair(tmp_path/'compat', config=COMPAT)
    compat = compare_adr031.compare_runs(a, b, config=Path(COMPAT))
    assert {row['wall']['target_limit'] for row in compat['scenarios'].values()} == {None}


def test_mann_whitney_p_separated_and_identical():
    from scripts.performance.compare_adr031 import mann_whitney_p
    low, high = [1.0 + i/100 for i in range(15)], [2.0 + i/100 for i in range(15)]
    assert mann_whitney_p(low, high) < 0.001
    assert mann_whitney_p(low, list(low)) > 0.4


@pytest.mark.parametrize('repetition', [0, 7, 4])
def test_output_identity_checks_every_ordinary_repetition(tmp_path, repetition):
    from scripts.performance import compare_adr031
    a, b = pair(tmp_path, config=BASELINE)
    (b/f'trials/event-center-ordinary-{repetition}/simulation/events.ndjson').write_text('different\n')
    report = compare_adr031.compare_runs(a, b, config=Path(BASELINE))
    assert report['scenarios']['event-center']['output_identity'] is False and report['status'] == 'failed'
