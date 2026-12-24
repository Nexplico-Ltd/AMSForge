# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Independent review reproductions: deadlines, observations, provenance and bounds."""
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import sys
import time
import zipfile
import pytest
from amsforge.backends.ngspice import inspection as inspection
from amsforge.backends.ngspice import inspection_identity as identity
from amsforge.backends.ngspice import inspection_process as process
from amsforge.backends.ngspice.inspection_evidence import canonical
from tests.backend.test_inspection import installed
from tests.backend.test_inspection_identity import make_installation
from tests.backend.test_inspection_process import run
from tests.backend.test_inspection_qualification import audit_module


def test_overflowing_child_number_is_a_failed_result(tmp_path,monkeypatch):
    path=tmp_path/'work/result.json'
    value=dict(probe_id='api',status='pass',code='ok',samples=[dict(circuit='one',time=10**400,values={})],events=[],apis=[],inputs=[])
    result=run(tmp_path,monkeypatch,f'from pathlib import Path; Path({str(path)!r}).write_text({json.dumps(value)!r})')
    assert result.code=='probe-invalid-result'


def test_empty_physical_success_is_rejected(tmp_path,monkeypatch):
    value=dict(probe_id='lifecycle',status='pass',code='ok',samples=[],events=[],apis=[],inputs=[])
    path=tmp_path/'work/result.json'
    monkeypatch.setattr(process,'_command',lambda *a:[sys.executable,'-c',f'from pathlib import Path; Path({str(path)!r}).write_text({json.dumps(value)!r})'])
    result=process.run_inspection_probe('lifecycle',tmp_path/'lib',tmp_path/'work',timeout_seconds=1,deadline=time.monotonic()+2)
    assert result.code=='probe-invalid-result'


def test_child_input_hash_must_match_captured_identity(installed,tmp_path,monkeypatch):
    original=inspection.run_inspection_probe
    def substituted(name,library,work,**kw):
        outcome=original(name,library,work,**kw)
        if name=='adc':
            value=json.loads((work/'result.json').read_bytes())
            value['inputs']=[dict(path=str(library.resolve()),sha256='0'*64)]
            (work/'result.json').write_bytes(canonical(value))
        return outcome
    monkeypatch.setattr(inspection,'run_inspection_probe',substituted)
    report=inspection.inspect_ngspice(installed,tmp_path/'out')
    assert report.status=='fail'
    assert any(c.code=='loaded-input-identity-mismatch' for c in report.checks)


def test_elapsed_final_passive_check_cannot_report_success(installed,tmp_path,monkeypatch):
    original=inspection.inspect_identity; calls=[]
    def delayed(library,**kwargs):
        result=original(library,**kwargs); calls.append(1)
        if len(calls)==2: time.sleep(.06)
        return result
    monkeypatch.setattr(inspection,'inspect_identity',delayed)
    report=inspection.inspect_ngspice(installed,tmp_path/'out',timeout=.05)
    assert report.status=='fail'
    assert any(c.code=='inspection-deadline' for c in report.checks)


def test_nonregular_sidecar_cannot_block_passive_inspection(tmp_path):
    library=make_installation(tmp_path/'root')
    sidecar=Path(str(library.resolve())+'.storage.json'); sidecar.unlink(); os.mkfifo(sidecar)
    # The wrapper must enforce the deadline even if a passive filesystem read stalls.
    wrapper=getattr(identity,'inspect_identity_bounded',None)
    assert wrapper is not None,'passive verification needs a supervised deadline'
    before=time.monotonic()
    snapshot=wrapper(library,work=tmp_path/'identity',deadline=before+1)
    assert any(c.status!='pass' for c in snapshot.checks)
    assert time.monotonic()-before<1.5


def test_saved_invalid_utf8_log_cannot_exceed_limit(tmp_path,monkeypatch):
    outcome=run(tmp_path,monkeypatch,"import os; os.write(1,b'\\xff'*1048576)")
    assert outcome.status=='fail'
    assert (tmp_path/'work/stdout.log').stat().st_size<=1048576


def test_acceptance_wheel_digest_is_recomputed(tmp_path):
    for launcher in ('docker','podman'):
        target=tmp_path/launcher/'wheels'; target.mkdir(parents=True)
        (target/'amsforge.whl').write_bytes(b'actual wheel bytes')
    evidence={p.relative_to(tmp_path).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in tmp_path.rglob('*') if p.is_file()}
    index=dict(schema_version='1.0',source_revision='a'*40,wheel_sha256='0'*64,images=dict(docker='sha256:'+'b'*64,podman='sha256:'+'c'*64),evidence=evidence)
    (tmp_path/'acceptance.json').write_bytes(canonical(index))
    with pytest.raises(ValueError,match='wheel digest'): audit_module().verify_acceptance(tmp_path)
