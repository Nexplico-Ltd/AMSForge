# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
import importlib.util
import json
import os
import pytest
from amsforge.performance.model import Scenario


def test_candidate_policy_selects_python_for_mixed_explicitly():
    from scripts.performance.engine_policy import scenario_engine
    assert scenario_engine('rust','event')=='rust'
    assert scenario_engine('rust','mixed')=='python'
    assert scenario_engine('python','event')=='python'
    with pytest.raises(ValueError):scenario_engine('auto','event')


def test_actual_engine_mismatch_is_rejected():
    from scripts.performance.engine_policy import validate_actual_engine
    with pytest.raises(ValueError,match='engine'):validate_actual_engine({},'rust',{})
    with pytest.raises(ValueError,match='engine'):validate_actual_engine({'event_engine':{'engine':'rust'}},'python',{})


def test_rust_trial_records_actual_engine_and_diagnostics(tmp_path):
    if importlib.util.find_spec('amsforge_rust_runtime') is None:
        if os.environ.get('AMSFORGE_REQUIRE_RUST_RUNTIME')=='1':pytest.fail('Required Rust runtime missing.')
        pytest.skip('Optional Rust runtime missing.')
    from scripts.performance.runner import run_trial
    for mode in ('ordinary','instrumented'):
        trial=run_trial(Scenario('event','event',10,10,1),mode,0,False,tmp_path/mode,event_engine='rust')
        assert trial.status=='success',trial.artifacts
        assert trial.provenance['event_engine']=={'requested':'rust','resolved':'rust','actual':'rust'}
        if mode=='instrumented':
            metrics=json.loads((tmp_path/mode/'telemetry/metrics.json').read_bytes())
            assert metrics['counters']['des.dispatch']>0
            assert metrics['counters']['rust.batch']>0
            assert metrics['counters']['rust.transfer_bytes']>0
        else:assert not (tmp_path/mode/'telemetry').exists()
