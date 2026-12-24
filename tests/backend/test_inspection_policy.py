# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
import json
from pathlib import Path
from amsforge.backends.ngspice.inspection_evidence import load_inspection_policy

ROOT = Path(__file__).resolve().parents[2]


def test_policy_matches_pinned_source_and_consumers():
    policy = load_inspection_policy()
    source = json.loads((ROOT/'docker/ngspice/source.json').read_bytes())
    assert policy['build'] == source
    assert policy['limits'] == dict(report_bytes=8388608, log_bytes=1048576, result_bytes=8388608, observations=100000)
    assert policy['models'] == ['analog.cm', 'digital.cm', 'spice2poly.cm', 'table.cm', 'xtradev.cm', 'xtraevt.cm']
    consumers = (ROOT/'src/amsforge/backends/ngspice/shared.py').read_text() + (ROOT/'native/cosim-worker/src/ngspice/library.rs').read_text()
    for api in policy['apis']:
        assert set(api) == {'name','required','consumer','level'}
        if api['required']: assert api['name'] in consumers or api['name'] == 'ngGet_Evt_NodeInfo'
    assert policy['probes'] == ['api','adc','dac','dff','lifecycle','osdi-composition','adc-repeat']
