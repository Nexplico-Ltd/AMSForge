# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""The ADR-031 driver runs three frozen executions per launcher with probes around each."""
import hashlib
import json
from pathlib import Path

import pytest

NAMES = ('baseline', 'event-compat', 'regression')
CONFIGS = ('baseline-adr031.json', 'event-compat-adr031.json', 'regression-adr031.json')


def setup(tmp_path, monkeypatch, *, exit_codes=(0, 0, 0)):
    from scripts.performance import env_probe, qualify_adr031 as d, qualify_rust as q
    events = []
    def capture(argv):
        if argv[0] == 'git':
            return '' if 'status' in argv else 'f'*40
        if len(argv) > 1 and argv[1] == 'ps':
            return ''
        if '{{.Id}}' in argv:
            return 'sha256:'+'a'*64
        if '{{json .Config.Env}}' in argv:
            return json.dumps(['AMSFORGE_REVISION='+'f'*40, 'AMSFORGE_SOURCE_DIRTY_STATE=clean'])
        raise AssertionError(argv)
    calls = []
    def launch(argv, log):
        events.append('launch')
        calls.append(argv)
        log.write_text('log')
        return exit_codes[len(calls)-1]
    monkeypatch.setattr(q, '_capture', capture)
    monkeypatch.setattr(q, '_launch', launch)
    monkeypatch.setattr(env_probe, 'snapshot', lambda mount, **kw: events.append('probe') or {'mount': str(mount), **kw})
    wheels = {}
    for role in ('before', 'after'):
        wheels[role] = tmp_path/f'{role}.whl'
        wheels[role].write_bytes(role.encode())
    freeze = tmp_path/'freeze.json'
    freeze.write_text(json.dumps({'revision': 'f'*40, 'wheels': {r: {'sha256': hashlib.sha256(p.read_bytes()).hexdigest()} for r, p in wheels.items()}}))
    return d, q, calls, events, wheels, freeze


def run(d, tmp_path, wheels, freeze, root='evidence'):
    return d.run_qualification('docker', 'pinned-image', tmp_path/root, freeze=freeze, wheels=wheels, device='sdc3')


def test_three_executions_in_frozen_order_with_arm_files(tmp_path, monkeypatch):
    d, q, calls, events, wheels, freeze = setup(tmp_path, monkeypatch)
    report = run(d, tmp_path, wheels, freeze)
    assert report['status'] == 'executed' and len(calls) == 3
    root = tmp_path/'evidence'
    for argv, name, config in zip(calls, NAMES, CONFIGS):
        text = ' '.join(argv)
        assert 'scripts/performance/'+config in text
        assert f'/artifacts/arms-{name}.json' in text and f'/artifacts/{name}' in text
        if name != 'regression':
            assert argv[argv.index('--config')+1] == 'scripts/performance/'+config
            assert argv[argv.index('--arms')+1] == f'/artifacts/arms-{name}.json'
    for name in NAMES[:2]:
        arms = json.loads((root/f'arms-{name}.json').read_text())['arms']
        assert [(a['label'], a['event_engine'], a['pythonpath']) for a in arms] == [('control', 'python', None), ('candidate', 'rust', None)]
    arms = json.loads((root/'arms-regression.json').read_text())['arms']
    assert [(a['label'], a['event_engine'], a['pythonpath']) for a in arms] == [('before', 'python', '/tmp/before'), ('after', 'python', '/tmp/current')]
    joined = ' '.join(calls[2])
    assert '/tmp/before' in joined and '/tmp/current' in joined and '--no-index' in joined
    assert (root/'wheels/before/before.whl').read_bytes() == b'before'


def test_probes_wrap_every_execution(tmp_path, monkeypatch):
    d, q, calls, events, wheels, freeze = setup(tmp_path, monkeypatch)
    run(d, tmp_path, wheels, freeze)
    assert events == ['probe', 'launch', 'probe']*3
    assert all((tmp_path/f'evidence/probes/{name}-{when}.json').is_file() for name in NAMES for when in ('before', 'after'))


def test_failed_execution_marks_report_failed_and_keeps_logs(tmp_path, monkeypatch):
    d, q, calls, events, wheels, freeze = setup(tmp_path, monkeypatch, exit_codes=(0, 1, 0))
    report = run(d, tmp_path, wheels, freeze)
    assert report['status'] == 'failed' and [e['exit_code'] for e in report['executions']] == [0, 1, 0]
    assert all((tmp_path/f'evidence/{name}.log').is_file() for name in NAMES)


def test_existing_evidence_root_is_refused(tmp_path, monkeypatch):
    d, q, calls, events, wheels, freeze = setup(tmp_path, monkeypatch)
    run(d, tmp_path, wheels, freeze)
    with pytest.raises(ValueError):
        run(d, tmp_path, wheels, freeze)


def test_hashes_detect_modification(tmp_path, monkeypatch):
    d, q, calls, events, wheels, freeze = setup(tmp_path, monkeypatch)
    run(d, tmp_path, wheels, freeze)
    root = tmp_path/'evidence'
    manifest = json.loads((root/'sha256.json').read_text())
    q.check_hashes(root, manifest)
    (root/'baseline.log').write_text('changed')
    with pytest.raises(ValueError):
        q.check_hashes(root, manifest)


@pytest.mark.parametrize('mutation', ['revision', 'wheel'])
def test_freeze_mismatch_is_refused_before_any_launch(tmp_path, monkeypatch, mutation):
    d, q, calls, events, wheels, freeze = setup(tmp_path, monkeypatch)
    data = json.loads(freeze.read_text())
    if mutation == 'revision':
        data['revision'] = '0'*40
    else:
        data['wheels']['after']['sha256'] = '0'*64
    freeze.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        run(d, tmp_path, wheels, freeze)
    assert calls == []


def test_driver_loads_frozen_configurations():
    from scripts.performance import qualify_adr031 as driver
    from amsforge.performance.codec import parse_config

    for _, name in driver.PLAN:
        config = parse_config((driver.CONFIG_DIR / name).read_bytes())
        assert config.repetitions == 15
