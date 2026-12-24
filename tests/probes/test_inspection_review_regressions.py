# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Regression cases reproduced by the independent M6.3 review."""
from dataclasses import replace
import io
import json
import os
import subprocess
import sys
import pytest
from amsforge.cli import main
from tests.probes.test_recording_reader import make_recording
from tests.probes.inspection_helpers import replace_observations
from tests.integration.test_project_probe_recording import inputs


def project_run(tmp_path):
    project,plan,policy=inputs(tmp_path)
    run=tmp_path/'run'
    assert main(['simulate','--event-engine','python','--project',str(project),'--probe-plan',str(plan),'--recording-policy',str(policy),'--output-dir',str(run)])==0
    return run


def test_assignment_time_mode_cannot_change_units(tmp_path,capsys):
    run=project_run(tmp_path)
    path=run/'assignments.ndjson';rows=[json.loads(line) for line in path.read_text().splitlines()]
    for row in rows:row['time']={'numerator':row.pop('tick'),'denominator':1}
    path.write_text(''.join(json.dumps(r)+'\n' for r in rows));capsys.readouterr()
    assert main(['probe','inspect','--run',str(run),'--tick-period','.1','--format','json'])==2
    assert capsys.readouterr().out==''


def test_control_characters_are_escaped_in_diagnostics(tmp_path,make_context,capsys):
    run,_=make_recording(tmp_path,make_context)
    (run/'assignments.ndjson').write_text('{"\\u001b[2J":0,"\\u001b[2J":1}\n')
    assert main(['probe','inspect','--run',str(run)])==2
    captured=capsys.readouterr()
    assert '\x1b' not in captured.err and '\\u001b' in captured.err


def test_c1_and_bidirectional_controls_are_escaped_in_text(tmp_path,make_context,capsys):
    from amsforge.probes.recording.codec import render_recording_metadata
    run,meta=make_recording(tmp_path,make_context)
    meta=replace(meta,signals=(replace(meta.signals[0],canonical_path=('top','x\x9b2J\u202e')),))
    (run/'probe-recording.json').write_bytes(render_recording_metadata(meta))
    assert main(['probe','inspect','--run',str(run)])==0
    text=capsys.readouterr().out
    assert '\x9b' not in text and '\u202e' not in text
    assert '\\u009b' in text and '\\u202e' in text


def test_buffered_stdout_failure_is_reported_before_return(tmp_path,make_context):
    from amsforge.probes.inspection.publish import publish_inspection
    from amsforge.probes.inspection.model import InspectionQuery
    run,_=make_recording(tmp_path,make_context)
    class BrokenRaw(io.RawIOBase):
        def writable(self):return True
        def write(self,value):raise BrokenPipeError('closed consumer')
    destination=io.TextIOWrapper(io.BufferedWriter(BrokenRaw(),buffer_size=65536))
    try:
        with pytest.raises(BrokenPipeError):
            publish_inspection(run,InspectionQuery(start_tick=100),format='json',output=None,stdout=destination)
    finally:
        try:destination.close()
        except BrokenPipeError:pass


def test_real_closed_pipe_cli_returns_one_without_shutdown_exception(tmp_path,make_context):
    run,_=make_recording(tmp_path,make_context)
    reader,writer=os.pipe();os.close(reader)
    with os.fdopen(writer,'wb') as output:
        result=subprocess.run([sys.executable,'-B','-m','amsforge','probe','inspect','--run',str(run),'--format','json','--from-tick','100'],stdout=output,stderr=subprocess.PIPE,text=True)
    assert result.returncode==1,result.stderr
    assert 'Exception ignored' not in result.stderr


def test_unhashable_sync_operation_has_located_input_diagnostic(tmp_path,make_context,capsys):
    run,_=make_recording(tmp_path,make_context)
    (run/'synchronization.ndjson').write_text('{"operation":[],"time":{"numerator":0,"denominator":1},"iteration":0}\n')
    assert main(['probe','inspect','--run',str(run)])==2
    captured=capsys.readouterr()
    assert captured.out=='' and 'synchronization.ndjson:1' in captured.err


def test_zero_denominator_nominal_reference_is_input_error(tmp_path,capsys):
    from amsforge.probes.recording.reader import RecordingReader
    from amsforge.probes.recording.codec import encode_observation
    run=project_run(tmp_path)
    rows=[json.loads(encode_observation(r)) for r in RecordingReader(run).iter_observations()]
    rows[-1]['references'].append(['nominal_time','1/0'])
    replace_observations(run,rows)
    assignments=run/'assignments.ndjson';values=[json.loads(line) for line in assignments.read_text().splitlines()]
    values[-1]['nominal_time']={'numerator':1,'denominator':1}
    assignments.write_text(''.join(json.dumps(r)+'\n' for r in values))
    (run/'manifest.json').unlink();capsys.readouterr()
    assert main(['probe','inspect','--run',str(run)])==2
    captured=capsys.readouterr()
    assert captured.out=='' and 'probe-observations.ndjson.gz:5' in captured.err


@pytest.mark.parametrize('change',['shape','missing-reference','mismatched-span'])
def test_origin_mapping_is_validated_against_ir(tmp_path,capsys,change):
    run=project_run(tmp_path);path=run/'origin-map.json';origin=json.loads(path.read_bytes())
    if change=='shape':origin['origins']=[{'bogus':'invalid mapping'}]
    if change=='missing-reference':origin['origins']=origin['origins'][:-1]
    if change=='mismatched-span':origin['origins'][0]['declaration_span']['path']='different.vams'
    path.write_text(json.dumps(origin));capsys.readouterr()
    assert main(['probe','inspect','--run',str(run)])==2
    captured=capsys.readouterr()
    assert captured.out=='' and 'origin-map.json' in captured.err


def test_large_positive_display_limit_does_not_overflow_sqlite(tmp_path,make_context,capsys):
    run,_=make_recording(tmp_path,make_context)
    assert main(['probe','inspect','--run',str(run),'--format','json','--limit',str(2**80)])==0
    assert json.loads(capsys.readouterr().out)['displayed_count']==2


@pytest.mark.parametrize('change',['nominal','mode'])
def test_recording_reference_and_mode_checks_do_not_require_supplemental_files(tmp_path,make_context,capsys,change):
    from fractions import Fraction
    from amsforge.probes.recording.reader import RecordingReader
    from amsforge.probes.recording.codec import encode_observation,render_recording_metadata
    run,meta=make_recording(tmp_path,make_context)
    if change=='nominal':
        rows=[json.loads(encode_observation(r)) for r in RecordingReader(run).iter_observations()]
        rows[-1]['references'].append(['nominal_time','1/0'])
        replace_observations(run,rows)
    else:
        (run/'probe-recording.json').write_bytes(render_recording_metadata(replace(meta,tick_period=Fraction(1,10))))
    assert main(['probe','inspect','--run',str(run)])==2
    captured=capsys.readouterr();assert captured.out=='' and 'probe-observations.ndjson.gz:' in captured.err
