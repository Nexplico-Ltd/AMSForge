# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
import json
from pathlib import Path
import sys
import time
import pytest
from amsforge.backends.ngspice import inspection_process as module


def run(tmp_path, monkeypatch, code, timeout=1):
    monkeypatch.setattr(module, '_command', lambda *args: [sys.executable,'-c',code])
    return module.run_inspection_probe('api',tmp_path/'library',tmp_path/'work',timeout_seconds=timeout,deadline=time.monotonic()+5)


def test_timeout_terminates_process_group(tmp_path, monkeypatch):
    before = time.monotonic()
    result = run(tmp_path,monkeypatch,"import subprocess,sys,time; subprocess.Popen([sys.executable,'-c','import time; time.sleep(30)']); time.sleep(30)",.1)
    assert result.code == 'probe-timeout'
    assert time.monotonic()-before < 2


def test_crash_retains_diagnostic_evidence(tmp_path, monkeypatch):
    result = run(tmp_path,monkeypatch,"import os,signal; print('diagnostic',flush=True); os.kill(os.getpid(),signal.SIGKILL)")
    assert result.status == 'fail'
    assert (tmp_path/'work/stdout.log').read_text() == 'diagnostic\n'


def test_log_limit_is_a_failure(tmp_path, monkeypatch):
    result = run(tmp_path,monkeypatch,"import sys; sys.stdout.write('x'*1100000)")
    assert result.code == 'probe-output-limit'
    assert (tmp_path/'work/stdout.log').stat().st_size <= 1048576


def test_result_limit_is_a_failure(tmp_path, monkeypatch):
    path = tmp_path/'work/result.json'
    result = run(tmp_path,monkeypatch,f"from pathlib import Path; Path({str(path)!r}).write_bytes(b'x'*8388609)")
    assert result.code == 'probe-output-limit'


def test_invalid_child_json_is_a_failure(tmp_path, monkeypatch):
    path=tmp_path/'work/result.json'
    result=run(tmp_path,monkeypatch,f"from pathlib import Path; Path({str(path)!r}).write_text('{{}}')")
    assert result.code == 'probe-invalid-result'


def test_exhausted_deadline_does_not_launch_child(tmp_path, monkeypatch):
    monkeypatch.setattr(module,'_command',lambda *a: pytest.fail('launched'))
    assert module.run_inspection_probe('api',tmp_path/'lib',tmp_path/'work',timeout_seconds=1,deadline=0).status == 'not-run'


def test_parent_never_loads_native_library(tmp_path, monkeypatch):
    import ctypes
    monkeypatch.setattr(ctypes,'CDLL',lambda *a,**k:pytest.fail('native load in parent'))
    result=run(tmp_path,monkeypatch,"raise SystemExit(1)")
    assert result.status == 'fail'


def test_success_result_is_validated_and_private_paths_are_normalized(tmp_path,monkeypatch):
    path=tmp_path/'work/result.json'
    from tests.backend.inspection_helpers import payload
    value=payload('api')
    result=run(tmp_path,monkeypatch,f"from pathlib import Path; import json; print({str(path)!r}); Path({str(path)!r}).write_text({json.dumps(value)!r})")
    assert result.status == 'pass'
    assert str(tmp_path/'work') not in (tmp_path/'work/stdout.log').read_text()


def test_compiler_duration_is_not_canonical_evidence(tmp_path,monkeypatch):
    run(tmp_path,monkeypatch,"print('Finished building model.va in 0.11s')")
    assert '0.11s' not in (tmp_path/'work/stdout.log').read_text()
