# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Independent-review regressions for lifecycle, evidence and input boundaries."""
from fractions import Fraction
import json
import os
from pathlib import Path
import signal
import sys
import time

import pytest

from amsforge.performance.codec import dumps


@pytest.mark.parametrize('unknown', [False, True])
def test_cleanup_does_not_treat_missing_scans_as_confirmed_exit(tmp_path, monkeypatch, unknown):
    from scripts.performance import runner
    from amsforge.performance.resources import sample_procfs
    original = runner.sample_procfs
    child_file = tmp_path/'child.pid'
    discovered = False
    def lose_scans():
        nonlocal discovered
        if discovered:
            return ()
        rows = original()
        if child_file.exists() and child_file.read_text():
            pid = int(child_file.read_text())
            if pid in {r.identity.pid for r in rows}:
                discovered = True
        return rows
    monkeypatch.setattr(runner, 'sample_procfs', lose_scans)
    if unknown:
        probe = getattr(runner, 'process_state', lambda identity: 'unknown')
        def unavailable(identity):
            if discovered and child_file.exists() and identity.pid == int(child_file.read_text()):
                return 'unknown'
            return probe(identity)
        monkeypatch.setattr(runner, 'process_state', unavailable, raising=False)
    script = Path(__file__).with_name('resource_child.py')
    try:
        if unknown:
            with pytest.raises(runner.CleanupError):
                runner.execute([sys.executable,str(script),str(child_file)],tmp_path,timeout=.5,interval=.01)
        else:
            result = runner.execute([sys.executable,str(script),str(child_file)],tmp_path,timeout=.5,interval=.01)
            assert result['cleanup_verified'] and result['timed_out']
            assert int(child_file.read_text()) not in {r.identity.pid for r in sample_procfs()}
        assert discovered
    finally:
        if child_file.exists() and child_file.read_text():
            try: os.kill(int(child_file.read_text()),signal.SIGKILL)
            except ProcessLookupError: pass


def test_interval_larger_than_deadline_cannot_hide_late_exit(tmp_path):
    from scripts.performance.runner import execute
    result = execute([sys.executable,'-c','import time; time.sleep(.2)'],tmp_path,timeout=.1,interval=1.)
    assert result['timed_out']
    assert result['wall_seconds'] < .8


def test_long_scenario_id_preserves_completed_evidence(tmp_path):
    from scripts.performance.runner import main
    config = tmp_path/'config.json'
    config.write_bytes(dumps(dict(schema_version='1.0',warmups=0,repetitions=1,scenarios=[
        dict(id=name,family='event',horizon=10,delay=10,probes=0) for name in ('short','a'*128)])))
    output = tmp_path/'report'
    assert main(['--config',str(config),'--output-dir',str(output)]) == 0
    rows = json.loads((output/'summary.json').read_text())['trials']
    assert len(rows) == 6 and all(r['status']=='success' for r in rows)
    assert {r['scenario_id'] for r in rows} == {'short','a'*128}
    assert all(len(r['id']) <= 128 for r in rows)


def test_rc_waveform_requires_horizon_coverage():
    import math
    from scripts.performance.workloads import check_rc_waveform
    zero = dict(time={'numerator':0,'denominator':1},voltages={'v(out)':0.})
    with pytest.raises(ValueError,match='coverage'):
        check_rc_waveform(iter([zero]),iter(()),horizon=Fraction(1,1000))
    rise = 1e6*(1e-6-.0005*(1-math.exp(-1e-6/.0005)))
    expected = 1+(rise-1)*math.exp(-(.001-1e-6)/.0005)
    final = dict(time={'numerator':1,'denominator':1000},voltages={'v(out)':expected})
    assert check_rc_waveform(iter([zero,final]),iter(()),horizon=Fraction(1,1000))['checked_samples']==2


def test_stdout_capture_is_bounded_and_declares_truncation(tmp_path):
    from scripts.performance.runner import execute
    result = execute([sys.executable,'-c','import sys; sys.stdout.buffer.write(b"a"*(2*1024*1024))'],
                     tmp_path,timeout=10,interval=.01)
    assert result['exit_code']==0
    assert (tmp_path/'process.log').stat().st_size <= 1024*1024
    assert result['log_truncated_bytes'] > 0


def test_operational_failure_keeps_completed_private_evidence(tmp_path,monkeypatch):
    from scripts.performance import runner
    config = tmp_path/'config.json'
    config.write_bytes(dumps(dict(schema_version='1.0',warmups=0,repetitions=1,
        scenarios=[dict(id='one',family='event',horizon=10,delay=10,probes=0)])))
    def broken(*args,**kwargs):
        directory=args[4]; directory.mkdir(); (directory/'completed-evidence').write_text('retain')
        raise ValueError('report generation failed')
    monkeypatch.setattr(runner,'run_trial',broken)
    assert runner.main(['--config',str(config),'--output-dir',str(tmp_path/'report')])==1
    assert list(tmp_path.glob('.report.performance-*/trials/*/completed-evidence'))


def test_cancellation_during_launch_keeps_child_owned(tmp_path):
    import subprocess
    code = '''import json,os,signal,sys
from pathlib import Path
from scripts.performance import runner
real=runner.subprocess.Popen
def launch(*args,**kwargs):
    child=real(*args,**kwargs)
    Path(sys.argv[1]).write_text(str(child.pid))
    os.kill(os.getpid(),signal.SIGTERM)
    return child
runner.subprocess.Popen=launch
r=runner.execute([sys.executable,'-c','import time; time.sleep(30)'],Path(sys.argv[2]),timeout=5,interval=.01)
print(json.dumps({'cancelled':r['cancelled'],'cleanup_verified':r['cleanup_verified']}))
'''
    try:
        result = subprocess.run([sys.executable,'-c',code,str(tmp_path/'root.pid'),str(tmp_path)],
                                capture_output=True,text=True,timeout=10)
        assert result.returncode==0,result.stderr
        assert json.loads(result.stdout)=={'cancelled':True,'cleanup_verified':True}
    finally:
        if (tmp_path/'root.pid').exists():
            try: os.killpg(int((tmp_path/'root.pid').read_text()),signal.SIGKILL)
            except ProcessLookupError: pass


def test_missing_procfs_root_cannot_attest_process_exit(monkeypatch):
    from amsforge.performance.resources import ProcessIdentity, process_state
    def unavailable(path, *args, **kwargs):
        raise FileNotFoundError('procfs unavailable')
    monkeypatch.setattr(Path,'read_text',unavailable)
    assert process_state(ProcessIdentity(123,456)) == 'unknown'
