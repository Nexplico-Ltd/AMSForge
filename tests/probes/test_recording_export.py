# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import json
import pytest
from tests.probes.test_recording_reader import make_recording


def test_csv_export_is_atomic_and_reproducible(tmp_path,make_context):
    from amsforge.probes.recording.export import export_recording
    directory,metadata=make_recording(tmp_path,make_context)
    first,second=tmp_path/'first',tmp_path/'second'
    export_recording(directory,first,format='csv')
    export_recording(directory,second,format='csv',signal_ids=(metadata.signals[0].signal_id,metadata.signals[0].signal_id))
    assert (first/'observations.csv').read_bytes() == (second/'observations.csv').read_bytes()
    assert (first/'export.json').read_bytes() == (second/'export.json').read_bytes()
    data=json.loads((first/'export.json').read_bytes())
    assert data['input_stream_sha256'] == metadata.stream_sha256
    with pytest.raises(OSError):
        export_recording(directory,first,format='csv')


@pytest.mark.parametrize('failure',['corrupt','legacy','selection','symlink','race','write'])
def test_export_failures_preserve_inputs_and_outputs(tmp_path,make_context,monkeypatch,failure):
    from amsforge.probes.recording.export import export_recording
    from amsforge.probes.recording.model import RecordingError
    import amsforge.probes.recording.export as module
    directory,_=make_recording(tmp_path,make_context)
    output=tmp_path/'output'
    kwargs={}
    if failure=='corrupt':
        stream=directory/'probe-observations.ndjson.gz'
        stream.write_bytes(stream.read_bytes()[:-8])
    elif failure=='legacy':
        (directory/'probe-recording.json').unlink()
    elif failure=='selection':kwargs['signal_ids']=('sig_'+'0'*64,)
    elif failure=='symlink':output.symlink_to(directory,target_is_directory=True)
    elif failure=='race':
        def race(stage,destination):
            destination.mkdir();(destination/'sentinel').write_text('keep')
            raise FileExistsError('concurrent winner')
        monkeypatch.setattr(module,'_publish_new_directory',race)
    elif failure=='write':
        def fail(*args,**kwargs):raise OSError('write failed')
        monkeypatch.setattr(module,'write_csv',fail)
    with pytest.raises((OSError,RecordingError)):
        export_recording(directory,output,format='csv',**kwargs)
    assert directory.exists()
    assert not list(tmp_path.glob('.output.amsforge-export-*'))
    if failure=='race':assert (output/'sentinel').read_text()=='keep'
    elif failure!='symlink':assert not output.exists()


def test_metadata_changed_during_export_cannot_be_published(tmp_path,make_context,monkeypatch):
    from amsforge.probes.recording.export import export_recording
    from amsforge.probes.recording.model import RecordingError
    import amsforge.probes.recording.export as module
    directory,_=make_recording(tmp_path,make_context)
    original=module.write_csv
    def change(reader,stream,**kwargs):
        count=original(reader,stream,**kwargs)
        (directory/'probe-recording.json').write_text('{}')
        return count
    monkeypatch.setattr(module,'write_csv',change)
    with pytest.raises(RecordingError):
        export_recording(directory,tmp_path/'output',format='csv')
    assert not (tmp_path/'output').exists()
