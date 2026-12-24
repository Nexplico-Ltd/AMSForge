# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Regression for the independently reviewed timing-scope acceptance hole."""
import json
import pytest
from amsforge.performance.codec import decode_trial,dumps
from amsforge.performance.report import summarize
from tests.performance.test_compare import bundle

BOUNDARY='CLI launch to exit; excludes inputs, plan preparation and postchecks'


def set_boundary(root,boundary,one=False):
    paths=sorted((root/'trials').glob('*/trial.json'))
    for path in (paths[:1] if one else paths):
        row=json.loads(path.read_bytes());row['provenance']['timing_boundary']=boundary
        path.write_bytes(dumps(row))
    rows=tuple(decode_trial(path.read_bytes()) for path in paths)
    (root/'summary.json').write_bytes(dumps(summarize(rows)))


@pytest.mark.parametrize('scope',['one_trial','all_candidate','both_sides'])
def test_different_or_unrecognized_timing_boundaries_are_rejected(tmp_path,scope):
    from scripts.performance.compare import compare_runs
    control=bundle(tmp_path/'control');candidate=bundle(tmp_path/'candidate',candidate=True)
    for root in (control,candidate):set_boundary(root,BOUNDARY)
    bad='excludes compilation time'
    set_boundary(candidate,bad,one=scope=='one_trial')
    if scope=='both_sides':set_boundary(control,bad)
    with pytest.raises(ValueError,match='timing boundary'):compare_runs(control,candidate)


def test_malformed_benchmark_provenance_returns_input_error(tmp_path):
    from scripts.performance.compare import main
    control=bundle(tmp_path/'control');candidate=bundle(tmp_path/'candidate',candidate=True)
    for root in (control,candidate):
        set_boundary(root,BOUNDARY)
        path=root/'environment.json';environment=json.loads(path.read_bytes());environment['benchmark_sources']=None;path.write_bytes(dumps(environment))
        paths=sorted((root/'trials').glob('*/trial.json'))
        for path in paths:
            row=json.loads(path.read_bytes());row['provenance']['benchmark_sources']=None;path.write_bytes(dumps(row))
        rows=tuple(decode_trial(path.read_bytes()) for path in paths)
        (root/'summary.json').write_bytes(dumps(summarize(rows)))
    output=tmp_path/'comparison.json'
    assert main(['--control',str(control),'--candidate',str(candidate),'--output',str(output)])==2
    assert not output.exists()
