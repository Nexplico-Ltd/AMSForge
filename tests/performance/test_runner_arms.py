# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""The runner executes two arms interleaved and writes one report tree per arm."""
import json

from amsforge.performance.codec import dumps
from amsforge.performance.model import Metric, TrialRecord

ARMS = {'schema_version': '1.0', 'arms': [
    {'label': 'control', 'pythonpath': None, 'event_engine': 'python'},
    {'label': 'candidate', 'pythonpath': None, 'event_engine': 'python'}]}


def write(path, document):
    path.write_bytes(dumps(document))
    return path


def configuration(path, *, warmups=0, repetitions=2):
    return write(path, dict(schema_version='1.0', warmups=warmups, repetitions=repetitions,
        scenarios=[dict(id='event', family='event', horizon=10, delay=10, probes=0)]))


def fake_trial(calls, failing=None):
    def run_trial(scenario, mode, repetition, warmup, directory, *, inputs=None, config=None,
                  event_engine='python', environment=None):
        key = (mode, repetition, warmup, directory.parent.parent.name)
        calls.append(key)
        directory.mkdir()
        status = 'semantic_failure' if key == failing else 'success'
        metrics = {'wall_seconds': Metric(1.0, 'seconds', 'm', 's', 'available')}
        record = TrialRecord(directory.name, scenario.id, mode, repetition, warmup, status, 0, metrics,
                             dict(process_id=1), {})
        from amsforge.performance.codec import encode_trial
        (directory/'trial.json').write_bytes(encode_trial(record))
        return record
    return run_trial


def test_arms_run_in_interleaved_order(tmp_path, monkeypatch):
    from scripts.performance import runner
    calls = []
    monkeypatch.setattr(runner, 'run_trial', fake_trial(calls))
    config = configuration(tmp_path/'config.json')
    arms = write(tmp_path/'arms.json', ARMS)
    runner.main(['--config', str(config), '--arms', str(arms), '--output-dir', str(tmp_path/'out')])
    assert calls == [('ordinary', 0, False, 'control'), ('ordinary', 0, False, 'candidate'),
                     ('ordinary', 1, False, 'candidate'), ('ordinary', 1, False, 'control'),
                     ('instrumented', 0, False, 'control'), ('instrumented', 0, False, 'candidate'),
                     ('profiled', 0, False, 'control'), ('profiled', 0, False, 'candidate')]


def test_failed_trial_is_retained_without_retry(tmp_path, monkeypatch):
    from scripts.performance import runner
    calls = []
    monkeypatch.setattr(runner, 'run_trial', fake_trial(calls, failing=('ordinary', 0, False, 'candidate')))
    config = configuration(tmp_path/'config.json')
    arms = write(tmp_path/'arms.json', ARMS)
    code = runner.main(['--config', str(config), '--arms', str(arms), '--output-dir', str(tmp_path/'out')])
    assert code == 1 and len(calls) == len(set(calls)) == 8
    statuses = {label: [row['status'] for row in json.loads((tmp_path/'out'/label/'summary.json').read_text())['trials']]
                for label in ('control', 'candidate')}
    assert statuses['candidate'].count('semantic_failure') == 1 and 'semantic_failure' not in statuses['control']


def test_arms_conflicts_with_event_engine(tmp_path):
    from scripts.performance import runner
    config = configuration(tmp_path/'config.json')
    arms = write(tmp_path/'arms.json', ARMS)
    assert runner.main(['--config', str(config), '--arms', str(arms), '--event-engine', 'python',
                        '--output-dir', str(tmp_path/'out')]) == 2


def test_real_arms_layout_and_loaded_code(tmp_path):
    from scripts.performance import runner
    config = configuration(tmp_path/'config.json', repetitions=1)
    arms = write(tmp_path/'arms.json', ARMS)
    assert runner.main(['--config', str(config), '--arms', str(arms), '--output-dir', str(tmp_path/'out')]) == 0
    for label in ('control', 'candidate'):
        tree = tmp_path/'out'/label
        assert json.loads((tree/'environment.json').read_text())['event_engine_policy'] == 'python'
        assert (tree/'summary.json').is_file() and (tree/'trials/event-ordinary-0/simulation').is_dir()
        assert len(json.loads((tree/'loaded-code.json').read_text())['sha256']) == 64
