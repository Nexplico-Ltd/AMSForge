# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from dataclasses import replace
from fractions import Fraction
import json
from pathlib import Path
import subprocess
import pytest
from tests.probes.test_recording_reader import make_recording


def test_fst_projection_and_exact_times(tmp_path,make_context):
    from amsforge.probes.recording.fst_export import prepare_fst, write_fst
    from amsforge.probes.recording.reader import RecordingReader
    from amsforge.probes.recording.model import Observation
    directory,_=make_recording(tmp_path,make_context,rows=lambda sid:(
        Observation(0,sid,'event_value','initial','integer',False,None,tick=0),
        Observation(1,sid,'event_value','event_commit','integer',True,0,tick=0,delta=0,phase='active',source_sequence=0),
        Observation(2,sid,'event_value','event_commit','integer',True,1,tick=0,delta=0,phase='nonblocking-update',source_sequence=1),
        Observation(3,sid,'event_value','event_commit','integer',True,0,tick=1,delta=1,phase='active',source_sequence=2)))
    reader=RecordingReader(directory)
    layout=prepare_fst(reader,signal_ids=None,tick_period=Fraction(1,10))
    assert layout.timescale_exponent == -1
    assert layout.record_count == 4
    from tests.container.test_fst_toolchain import tools
    writer=tools()/'amsforge-fst-writer'
    output=tmp_path/'wave.fst'
    write_fst(reader,output,layout,writer_path=writer)
    decoded=subprocess.run([str(writer.with_name('amsforge-fst-read')),str(output)],text=True,capture_output=True)
    assert decoded.returncode==0,decoded.stderr
    values=[json.loads(line) for line in decoded.stdout.splitlines() if json.loads(line)['kind']=='value']
    assert [(row['time'],row['value']) for row in values] == [(0,'1'),(1,'0')]


@pytest.mark.parametrize('case', ['missing-period','third','late-nonbinary','overflow'])
def test_fst_rejects_unrepresentable_or_nonbinary_data(tmp_path,make_context,case):
    from amsforge.probes.recording.fst_export import prepare_fst
    from amsforge.probes.recording.model import Observation,RecordingError
    from amsforge.probes.recording.reader import RecordingReader
    period=None if case=='missing-period' else Fraction(1,3) if case=='third' else Fraction(1)
    directory,_=make_recording(tmp_path,make_context,rows=lambda sid:(
        Observation(0,sid,'event_value','initial','integer',True,0,tick=0),
        Observation(1,sid,'event_value','event_commit','integer',True,2 if case=='late-nonbinary' else 1,
                    tick=2**64 if case=='overflow' else 1,source_sequence=0)))
    with pytest.raises(RecordingError):
        prepare_fst(RecordingReader(directory),signal_ids=None,tick_period=period)


def test_fst_maximum_uint64_timestamp_is_preserved(tmp_path,make_context):
    from amsforge.probes.recording.fst_export import prepare_fst
    from amsforge.probes.recording.model import Observation
    from amsforge.probes.recording.reader import RecordingReader
    directory,_=make_recording(tmp_path,make_context,rows=lambda sid:(
        Observation(0,sid,'event_value','initial','integer',True,0,tick=0),
        Observation(1,sid,'event_value','event_commit','integer',True,1,tick=2**64-1,source_sequence=0)))
    assert prepare_fst(RecordingReader(directory),signal_ids=None,tick_period=Fraction(1)).timescale_exponent == 0


def test_fst_timescale_depends_on_observed_times_not_unused_ticks(tmp_path,make_context):
    from amsforge.probes.recording.fst_export import prepare_fst
    from amsforge.probes.recording.model import Observation
    from amsforge.probes.recording.reader import RecordingReader
    directory,_=make_recording(tmp_path,make_context,rows=lambda sid:(
        Observation(0,sid,'event_value','initial','integer',True,0,tick=0),
        Observation(1,sid,'event_value','event_commit','integer',True,1,tick=10**20)))
    assert prepare_fst(RecordingReader(directory),signal_ids=None,tick_period=Fraction(1,10**20)).timescale_exponent==0


def test_fst_unknown_aliases_repeatability_and_size(tmp_path,make_context):
    from amsforge.probes.recording.export import export_recording
    from amsforge.probes.recording.codec import render_recording_metadata
    from amsforge.probes.recording.model import Observation
    from tests.container.test_fst_toolchain import tools
    def rows(sid):
        yield Observation(0,sid,'event_value','initial','integer',False,None,tick=0)
        for tick in range(1,10001):
            yield Observation(tick,sid,'event_value','event_commit','integer',True,tick%2,tick=tick,source_sequence=tick-1)
    directory,metadata=make_recording(tmp_path,make_context,rows=rows)
    signal=replace(metadata.signals[0],aliases=(('other','renamed'),))
    (directory/'probe-recording.json').write_bytes(render_recording_metadata(replace(metadata,signals=(signal,))))
    writer=tools()/'amsforge-fst-writer'
    for name in ('first','second'):
        export_recording(directory,tmp_path/name,format='fst',tick_period=Fraction(1,10),writer_path=writer)
    fst=(tmp_path/'first/waveforms.fst').read_bytes()
    assert fst == (tmp_path/'second/waveforms.fst').read_bytes()
    decoded=subprocess.run([str(writer.with_name('amsforge-fst-read')),str(tmp_path/'first/waveforms.fst')],text=True,capture_output=True,check=True)
    records=[json.loads(line) for line in decoded.stdout.splitlines()]
    variables=[row for row in records if row['kind']=='var']
    assert {row['name'] for row in variables} == {'x','renamed'}
    assert len({row['handle'] for row in variables}) == 1
    assert next(row for row in records if row['kind']=='value')['value'] == 'x'
    vcd='$timescale 100ms $end\n$var wire 1 ! x $end\n$enddefinitions $end\n#0\nx!\n'+''.join(f'#{tick}\n{tick%2}!\n' for tick in range(1,10001))
    assert len(fst) < len(vcd.encode()) / 4


@pytest.mark.parametrize('case',['unknown','mixed-override','missing-writer','changed-input','writer-failure'])
def test_fst_failures_never_publish(tmp_path,make_context,monkeypatch,case):
    from amsforge.probes.recording.export import export_recording
    from amsforge.probes.recording.codec import render_recording_metadata
    from amsforge.probes.recording.model import RecordingError
    import amsforge.probes.recording.fst_export as module
    directory,metadata=make_recording(tmp_path,make_context)
    kwargs={'tick_period':Fraction(1)}
    if case=='unknown': kwargs['signal_ids']=('unknown',)
    elif case=='mixed-override':
        (directory/'probe-recording.json').write_bytes(render_recording_metadata(replace(metadata,tick_period=Fraction(1))))
    elif case=='missing-writer': kwargs['writer_path']=tmp_path/'absent'
    else:
        from tests.container.test_fst_toolchain import tools
        kwargs['writer_path']=tools()/'amsforge-fst-writer'
        if case=='changed-input':
            original=module.prepare_fst
            def change(*args,**options):
                layout=original(*args,**options)
                stream=directory/'probe-observations.ndjson.gz'
                stream.write_bytes(stream.read_bytes()[:-8])
                return layout
            monkeypatch.setattr(module,'prepare_fst',change)
        else:
            def fail(*args,**options):raise BrokenPipeError('native writer exited')
            monkeypatch.setattr(module.subprocess,'Popen',fail)
    with pytest.raises((RecordingError,OSError)):
        export_recording(directory,tmp_path/'output',format='fst',**kwargs)
    assert not (tmp_path/'output').exists()
    assert not list(tmp_path.glob('.output.amsforge-export-*'))
