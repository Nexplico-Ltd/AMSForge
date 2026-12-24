# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import hashlib
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from amsforge.cli import main

ROOT=Path(__file__).resolve().parents[2]
REFERENCE=ROOT/'benchmarks/cdr'


def verify(saved_run,output):
    return main(['verify',str(saved_run),'--reference',str(REFERENCE),'--output-dir',str(output)])


def corrupt_recovered_bit(saved_run):
    from fractions import Fraction
    path=saved_run/'cdr-events.ndjson'
    rows=[json.loads(line) for line in path.read_bytes().splitlines()]
    row=next(r for r in rows if r['signal']=='recovered_data' and r['operation']=='assignment' and Fraction(**r['time'])>Fraction(128,10**9))
    row['value']=1-row['value']
    content=''.join(json.dumps(row)+'\n' for row in rows).encode();path.write_bytes(content)
    manifest=json.loads((saved_run/'manifest.json').read_bytes());manifest['cdr_observations']['cdr-events.ndjson']=hashlib.sha256(content).hexdigest()
    (saved_run/'manifest.json').write_text(json.dumps(manifest))


def test_verify_pass_exit_zero(saved_run,tmp_path):
    output=tmp_path/'verified'
    assert verify(saved_run,output)==0
    assert set(p.name for p in output.iterdir())=={'verification.json'}
    assert json.loads((output/'verification.json').read_bytes())['status']=='passed'


def test_verify_numerical_failure_publishes_exit_one(saved_run,tmp_path):
    corrupt_recovered_bit(saved_run)
    output=tmp_path/'failed'
    assert verify(saved_run,output)==1
    result=json.loads((output/'verification.json').read_bytes())
    assert result['families']['recovered_data']['status']=='failed'
    assert result['dut_measurements']['recovered_data']['bit_errors']==1


def test_verify_input_error_exit_two_no_output(saved_run,tmp_path,capsys):
    (saved_run/'cdr-vctrl.ndjson').write_text('{}\n')
    output=tmp_path/'invalid'
    assert verify(saved_run,output)==2
    assert not output.exists() and not list(tmp_path.glob('.invalid.amsforge-*'))
    assert 'hash' in capsys.readouterr().err


def test_report_failed_verification_exit_zero(saved_run,tmp_path,capsys):
    corrupt_recovered_bit(saved_run);output=tmp_path/'failed'
    assert verify(saved_run,output)==1
    assert main(['report',str(output)])==0
    text=capsys.readouterr().out
    assert 'Status: failed' in text and 'bit errors' in text
    destination=tmp_path/'report 日本語.md'
    assert main(['report',str(output),'--format','markdown','--output',str(destination)])==0
    assert destination.read_text().startswith('# CDR verification')


def test_report_error_exit_two_no_output(tmp_path):
    report=tmp_path/'report.md'
    assert main(['report',str(tmp_path/'missing'),'--output',str(report)])==2
    assert not report.exists()


def test_malformed_nested_result_returns_two_without_report(verification_value,tmp_path):
    value=deepcopy(verification_value);value['dut_measurements']['control']=[]
    directory=tmp_path/'malformed';directory.mkdir()
    (directory/'verification.json').write_text(json.dumps(value))
    report=tmp_path/'report.md'
    assert main(['report',str(directory),'--output',str(report)])==2
    assert not report.exists()


def test_malformed_source_identity_returns_two_without_result(saved_run,tmp_path):
    path=saved_run/'manifest.json';value=json.loads(path.read_bytes())
    value['sources'][0]=None;path.write_text(json.dumps(value))
    output=tmp_path/'invalid'
    assert verify(saved_run,output)==2
    assert not output.exists()


def test_cli_verification_repeats_without_mutation_or_analog_tools(saved_run,tmp_path,monkeypatch):
    monkeypatch.setenv('AMSFORGE_REVISION','d'*40)
    def no_process(*args,**kwargs):raise AssertionError('verification started an external process')
    monkeypatch.setattr(subprocess,'run',no_process)
    before={p.relative_to(saved_run):hashlib.sha256(p.read_bytes()).hexdigest() for p in saved_run.rglob('*') if p.is_file()}
    for name in ('first','second'):assert verify(saved_run,tmp_path/name)==0
    assert (tmp_path/'first/verification.json').read_bytes()==(tmp_path/'second/verification.json').read_bytes()
    assert before=={p.relative_to(saved_run):hashlib.sha256(p.read_bytes()).hexdigest() for p in saved_run.rglob('*') if p.is_file()}


@pytest.mark.parametrize('profiled',[False,True])
def test_installed_wheel_verifies_without_repo_imports(saved_run,profiled_saved_run,tmp_path,profiled,discontinuity_evidence):
    if profiled: saved_run=profiled_saved_run
    else:
        # Both fixtures share a saved root; restore legacy evidence for this case.
        manifest=json.loads((saved_run/'manifest.json').read_bytes())
        manifest.pop('ngspice_solver');manifest['cdr_input_evidence']['artifacts'].pop('inputs/solver-profile.json')
        (saved_run/'manifest.json').write_text(json.dumps(manifest))
    manifest=json.loads((saved_run/'manifest.json').read_bytes())
    manifest['ngspice_discontinuity_capability']=discontinuity_evidence
    (saved_run/'manifest.json').write_text(json.dumps(manifest))
    wheels=tmp_path/'wheels';installed=tmp_path/'installed';cwd=tmp_path/'outside';cwd.mkdir()
    build=subprocess.run([sys.executable,'-m','pip','wheel','--no-deps','--no-build-isolation','--wheel-dir',str(wheels),str(ROOT)],capture_output=True,text=True)
    assert build.returncode==0,build.stdout+build.stderr
    install=subprocess.run([sys.executable,'-m','pip','install','--no-deps','--target',str(installed),str(next(wheels.glob('*.whl')))],capture_output=True,text=True)
    assert install.returncode==0,install.stdout+install.stderr
    environment={**os.environ,'PYTHONPATH':str(installed),'AMSFORGE_REVISION':'d'*40}
    script="import amsforge, importlib.util; assert importlib.util.find_spec('benchmarks') is None; from amsforge.cli import main; import sys; sys.exit(main(sys.argv[1:]))"
    result=subprocess.run([sys.executable,'-c',script,'verify',str(saved_run),'--reference',str(REFERENCE),'--output-dir',str(tmp_path/'wheel-result')],
                          cwd=cwd,env=environment,capture_output=True,text=True)
    assert result.returncode==0,result.stdout+result.stderr

    for schema in ('1.0','1.1'):
        value=json.loads((tmp_path/'wheel-result/verification.json').read_bytes())
        if schema=='1.0':
            value['schema_version']='1.0'
            value['provenance']['execution'].pop('ngspice_solver',None)
            value['provenance'].pop('solver_profile_json',None)
        directory=tmp_path/('report-'+schema);directory.mkdir()
        (directory/'verification.json').write_text(json.dumps(value))
        rendered=subprocess.run([sys.executable,'-c',script,'report',str(directory),'--format','markdown'],cwd=cwd,env=environment,capture_output=True,text=True)
        assert rendered.returncode==0,rendered.stdout+rendered.stderr
        assert 'Solver precision:' in rendered.stdout
        assert 'External-input discontinuity: external-discontinuity-v1' in rendered.stdout
