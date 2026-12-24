# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import csv
import io
import json
from fractions import Fraction
from tests.probes.test_recording_reader import make_recording


def test_csv_preserves_every_record_and_round_trip_value(tmp_path,make_context):
    from amsforge.probes.recording.reader import RecordingReader
    from amsforge.probes.recording.csv_export import write_csv
    directory,_=make_recording(tmp_path,make_context)
    output=io.StringIO(newline='')
    assert write_csv(RecordingReader(directory),output) == 2
    rows=list(csv.DictReader(io.StringIO(output.getvalue())))
    assert [row['value'] for row in rows] == ['0','1']
    assert [row['acquisition'] for row in rows] == ['initial','event_commit']
    assert rows[0]['path'] == 'top.x'
    assert rows[0]['phase'] == '' and rows[1]['phase'] == 'active'
    assert rows[0]['initialized'] == 'true'
    assert rows[0]['tick'] == '0' and rows[0]['time_numerator'] == ''
    assert '\r\n' not in output.getvalue()


def test_csv_retains_null_real_exact_time_and_quoted_references(tmp_path,make_context):
    from amsforge.probes.recording.model import Observation
    from amsforge.probes.recording.reader import RecordingReader
    from amsforge.probes.recording.csv_export import write_csv
    directory,_=make_recording(tmp_path,make_context,source='module top; real x; initial x=0.125; endmodule',
        rows=lambda sid:(Observation(0,sid,'event_value','initial','real',False,None,physical_time=Fraction(0)),
                         Observation(1,sid,'event_value','event_commit','real',True,-0.0,physical_time=Fraction(1,3),
                                     delta=2,phase='nonblocking-update',source_sequence=0,references=(('statement_id','stmt,1"'),))))
    output=io.StringIO(newline='')
    assert write_csv(RecordingReader(directory),output) == 2
    rows=list(csv.DictReader(io.StringIO(output.getvalue())))
    assert rows[0]['value']=='' and rows[0]['initialized']=='false'
    assert float(rows[1]['value']).hex()=='-0x0.0p+0'
    assert (rows[1]['time_numerator'],rows[1]['time_denominator'])==('1','3')
    assert json.loads(rows[1]['references'])=={'statement_id':'stmt,1"'}
