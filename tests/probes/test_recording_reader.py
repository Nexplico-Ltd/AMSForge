# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from dataclasses import replace
import hashlib
import json
import os
import pytest


def make_recording(tmp_path, make_context, *, source=None, rows=None):
    from amsforge.probes import ProbeConfig, ProbeRequest, build_probe_environment, standard_operations, validate_probes
    from amsforge.probes.recording.model import RecordingPolicy, Observation, RecordingMetadata
    from amsforge.probes.recording.prepare import prepare_recording
    from amsforge.probes.recording.sink import RecordingSink
    from amsforge.probes.recording.codec import render_recording_metadata
    context = make_context(source) if source is not None else make_context()
    environment = build_probe_environment(context, deck_bytes=None)
    plan = validate_probes(context, ProbeConfig((ProbeRequest('top.x', 'event_value'),)),
                           registry=standard_operations(), environment=environment).probe_plan
    prepared = prepare_recording(context, plan, RecordingPolicy(False), environment=environment, horizon=None)
    directory = tmp_path/'recorded'
    directory.mkdir()
    sink = RecordingSink(directory)
    observations = rows(prepared.signals[0].signal_id) if rows is not None else (
        Observation(0, prepared.signals[0].signal_id, 'event_value', 'initial', 'integer', True, 0, tick=0),
        Observation(1, prepared.signals[0].signal_id, 'event_value', 'event_commit', 'integer', True, 1, tick=0, delta=0, phase='active', source_sequence=0))
    for observation in observations:sink.append(observation)
    path = sink.finish()
    os.replace(path, directory/'probe-observations.ndjson.gz')
    metadata = RecordingMetadata(prepared.signals, plan, prepared.policy, (('source_sha256', 'a'*64),),
                                 'probe-observations.ndjson.gz', hashlib.sha256((directory/'probe-observations.ndjson.gz').read_bytes()).hexdigest(),
                                 sink.total_count, sink.counts)
    (directory/'probe-recording.json').write_bytes(render_recording_metadata(metadata))
    return directory, metadata


def test_reader_round_trip_and_metadata_integrity(tmp_path, make_context):
    from amsforge.probes.recording.reader import RecordingReader
    from amsforge.probes.recording.codec import render_recording_metadata, read_recording_metadata
    directory, metadata = make_recording(tmp_path, make_context)
    assert read_recording_metadata(render_recording_metadata(metadata)) == metadata
    reader = RecordingReader(directory)
    assert [row.value for row in reader.iter_observations()] == [0, 1]
    assert reader.metadata == metadata


@pytest.mark.parametrize('case', ['late','nonzero'])
def test_initial_state_must_precede_commits_at_zero(tmp_path,make_context,case):
    from amsforge.probes.recording.model import Observation,RecordingError
    from amsforge.probes.recording.reader import RecordingReader
    def rows(sid):
        initial=Observation(0,sid,'event_value','initial','integer',False,None,tick=1 if case=='nonzero' else 0)
        commit=Observation(1,sid,'event_value','event_commit','integer',True,1,tick=1 if case=='nonzero' else 0)
        return (replace(commit,sequence=0),replace(initial,sequence=1)) if case=='late' else (initial,commit)
    directory,_=make_recording(tmp_path,make_context,rows=rows)
    with pytest.raises(RecordingError):list(RecordingReader(directory).iter_observations())


def test_completed_event_recording_cannot_omit_initial_state(tmp_path,make_context):
    from amsforge.probes.recording.model import RecordingError
    from amsforge.probes.recording.codec import read_recording_metadata
    directory,metadata=make_recording(tmp_path,make_context)
    data=json.loads((directory/'probe-recording.json').read_bytes())
    data['counts']=[[sid,kind,count] for sid,kind,count in data['counts'] if kind != 'initial']
    data['total_count']=1
    with pytest.raises(RecordingError):
        read_recording_metadata(json.dumps(data).encode())


@pytest.mark.parametrize('change', ['path', 'symlink', 'digest', 'count', 'truncated', 'version', 'duplicates'])
def test_reader_rejects_path_escape_symlink_and_truncation(tmp_path, make_context, change):
    from amsforge.probes.recording.model import RecordingError
    from amsforge.probes.recording.reader import RecordingReader
    directory, metadata = make_recording(tmp_path, make_context)
    path = directory/'probe-recording.json'
    data = json.loads(path.read_bytes())
    stream = directory/'probe-observations.ndjson.gz'
    if change == 'path': data['stream_path'] = '../probe-observations.ndjson.gz'
    elif change == 'digest': data['stream_sha256'] = '0'*64
    elif change == 'count': data['total_count'] = 3
    elif change == 'version': data['schema_version'] = '2.0'
    elif change == 'truncated': stream.write_bytes(stream.read_bytes()[:-8])
    elif change == 'symlink':
        target = directory/'original.gz'
        stream.rename(target)
        stream.symlink_to(target)
    elif change == 'duplicates':
        path.write_text('{"schema_version":"1.0",'+path.read_text()[1:])
    if change != 'duplicates': path.write_text(json.dumps(data))
    with pytest.raises(RecordingError):
        list(RecordingReader(directory).iter_observations())
