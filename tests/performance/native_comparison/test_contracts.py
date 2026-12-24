# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Fixed schedules cannot omit or relabel required observations."""
from collections import Counter
import importlib
import pytest


def api():
    try:
        return importlib.import_module('scripts.performance.native_comparison.contracts')
    except ModuleNotFoundError:
        pytest.fail('new comparison contracts are missing')


def test_schedule_matches_complete_policy():
    rows = api().schedule()
    assert len(rows) == 1920
    assert len({r['trial_id'] for r in rows}) == 1920
    assert Counter(r['launcher'] for r in rows) == {'docker': 960, 'podman': 960}
    assert set(Counter((r['launcher'], r['boundary'], r['case_id']) for r in rows).values()) == {30}
    first = [r for r in rows if r['launcher'] == 'docker' and r['boundary'] == 'worker' and r['case_index'] == 0]
    assert [r['arm'] for r in first[:3]] == ['P', 'H', 'N']
    assert [''.join(r['arm'] for r in first[i:i+3]) for i in range(3, 18, 3)] == ['PHN','HNP','NPH','NHP','PNH']
    assert [r['arm'] for r in first[20:24]] == ['shipping-before','shipping-after','shipping-after','shipping-before']
    cases = api().case_definitions()
    assert len(cases) == 16
    assert [(c['parameters']['horizon'], c['parameters']['delay'], c['parameters']['probes']) for c in cases[:8]] == [
        (4000000,10000,1),(4000000,1000,1),(4000000,100000,1),(4000000,10000,0),
        (4000000,10000,16),(4000000,1000,16),(8000000,10000,1),(4000000,4000000,0)]
    assert [c['id'] for c in cases[8:14]] == ['source-cross-'+v+'-'+r for v in ('cross-only','half-step','feedback') for r in ('plain','recorded')]


@pytest.mark.parametrize('change', [{'repeat':True}, {'extra':1}, {'schema_version':'1.0'}, {'case_index':-1}])
def test_strict_trial_identity(change):
    c = api()
    row = dict(c.schedule()[0], **change)
    with pytest.raises(ValueError):
        c.validate('key', row)
