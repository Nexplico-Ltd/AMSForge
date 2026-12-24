# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
import hashlib
import importlib.util
import json
import os
import pytest
from amsforge.cli import main
from tests.integration.test_project_probe_recording import inputs

@pytest.fixture(autouse=True)
def require_runtime():
    if importlib.util.find_spec('amsforge_rust_runtime') is None:
        if os.environ.get('AMSFORGE_REQUIRE_RUST_RUNTIME')=='1':pytest.fail('Required Rust runtime missing.')
        pytest.skip('Optional Rust runtime is not installed.')


def test_project_rust_traces_recordings_and_state_match(tmp_path):
    from amsforge.probes.recording import RecordingReader
    project,plan,policy=inputs(tmp_path)
    base=['simulate','--project',str(project),'--until-tick','2','--probe-plan',str(plan),'--recording-policy',str(policy)]
    for engine in ('python','rust'):
        assert main([*base,'--event-engine',engine,'--output-dir',str(tmp_path/engine)])==0
    for name in ('model.ir.json','origin-map.json','events.ndjson','assignments.ndjson','state.json','probe-observations.ndjson.gz'):
        assert (tmp_path/'python'/name).read_bytes()==(tmp_path/'rust'/name).read_bytes(),name
    a=RecordingReader(tmp_path/'python');b=RecordingReader(tmp_path/'rust')
    assert list(a.iter_observations())==list(b.iter_observations())
    saved=json.loads((tmp_path/'rust'/'manifest.json').read_bytes())
    assert saved['event_engine']['extension_sha256']
    assert json.loads(dict(b.metadata.provenance)['execution_identity'])['event_engine']==saved['event_engine']


@pytest.mark.parametrize('operation',['append','finish','fsync'])
def test_rust_output_failure_is_not_published(tmp_path,monkeypatch,operation):
    project,plan,policy=inputs(tmp_path)
    def fail(*a,**kw):raise OSError('injected output failure')
    if operation=='fsync':monkeypatch.setattr('os.fsync',fail)
    else:monkeypatch.setattr('amsforge.probes.recording.sink.RecordingSink.'+operation,fail)
    output=tmp_path/'output'
    assert main(['simulate','--project',str(project),'--event-engine','rust','--until-tick','2','--probe-plan',str(plan),'--recording-policy',str(policy),'--output-dir',str(output)])==1
    assert not output.exists()
    assert not list(tmp_path.glob('.output.amsforge-*'))


def test_rust_preserves_existing_destination(tmp_path):
    project,plan,policy=inputs(tmp_path)
    output=tmp_path/'output';output.mkdir();(output/'keep').write_text('preserved')
    assert main(['simulate','--project',str(project),'--event-engine','rust','--output-dir',str(output)])==1
    assert (output/'keep').read_text()=='preserved'


@pytest.mark.parametrize('change',['digest','missing','protocol'])
def test_saved_engine_tampering_is_rejected(tmp_path,change):
    from amsforge.probes.recording import RecordingReader
    from amsforge.probes.recording.model import RecordingError
    project,plan,policy=inputs(tmp_path)
    output=tmp_path/'output'
    assert main(['simulate','--project',str(project),'--event-engine','rust','--until-tick','2','--probe-plan',str(plan),'--recording-policy',str(policy),'--output-dir',str(output)])==0
    manifest=json.loads((output/'manifest.json').read_bytes())
    if change=='digest':manifest['event_engine']['extension_sha256']='0'*64
    elif change=='missing':manifest.pop('event_engine')
    else:manifest['event_engine']['protocol_version']=1
    (output/'manifest.json').write_text(json.dumps(manifest))
    with pytest.raises(RecordingError,match='engine'):RecordingReader(output)


def test_project_rust_accepts_unreachable_supported_expression(tmp_path,capsys):
    from tests.integration.test_project_cli import fixture
    project=fixture(tmp_path,'module top; integer x; initial if (0) x=2/2; else x=1; endmodule')
    assert main(['simulate','--project',str(project),'--event-engine','rust','--output-dir',str(tmp_path/'output')])==0
    assert not capsys.readouterr().err
    state=json.loads((tmp_path/'output'/'state.json').read_text())
    assert state['declarations'][0]['value']==1
