# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
import json
from pathlib import Path
import pytest
from amsforge.cli import main
from amsforge.backends.ngspice import inspection_commands as commands
from amsforge.backends.ngspice.inspection_evidence import InspectionCheck, InspectionReport, empty_identity


def args(tmp_path): return ['backend','inspect','ngspice','--library',str(tmp_path/'lib'),'--output-dir',str(tmp_path/'out')]


@pytest.mark.parametrize('limit',['0','-1','nan','inf'])
@pytest.mark.parametrize('option',['--timeout','--probe-timeout'])
def test_invalid_limits_return_2(tmp_path,limit,option):
    assert main(args(tmp_path)+[option,limit])==2


def test_missing_library_publishes_failed_bundle(tmp_path,capsys):
    assert main(args(tmp_path)+['--format','json'])==1
    stdout=capsys.readouterr().out
    data=json.loads(stdout)
    assert data['report']['status']=='fail'
    assert data['output_dir']==str(tmp_path/'out')
    assert 'output_dir' not in json.loads((tmp_path/'out/report.json').read_bytes())


def test_all_pass_returns_0_and_dispatches_before_source_handling(tmp_path,monkeypatch,capsys):
    report=InspectionReport('1.0','1.0','a'*64,'pass',empty_identity(),(InspectionCheck('test',True,'pass','ok',(),()),),())
    monkeypatch.setattr(commands,'inspect_ngspice',lambda *a,**k:report)
    assert main(args(tmp_path))==0
    assert 'pass' in capsys.readouterr().out


def test_publication_error_returns_2(tmp_path,capsys):
    (tmp_path/'out').mkdir()
    assert main(args(tmp_path))==2
    assert 'output' in capsys.readouterr().err


def test_missing_required_arguments_return_2():
    assert main(['backend','inspect','ngspice'])==2
