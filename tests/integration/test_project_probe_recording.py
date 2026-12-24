# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import hashlib
import json
from pathlib import Path
import pytest
from amsforge.cli import main
from tests.integration.test_project_cli import fixture


def inputs(tmp_path):
    project=fixture(tmp_path,'module top; integer x; initial begin x=0; x=0; x<=1; #1 x=0; end endmodule')
    config=tmp_path/'probes.json'
    config.write_text(json.dumps({'schema_version':'1.0','probes':[{'select':'top.x','operation':'event_value'}]}))
    plan=tmp_path/'plan.json'
    assert main(['probe','validate','--project',str(project),'--config',str(config),'--output',str(plan)]) == 0
    policy=tmp_path/'recording.yaml'
    policy.write_text('schema_version: "1.0"\naccepted_analog_samples: false\n')
    return project,plan,policy


def test_project_recording_keeps_legacy_traces_and_initialization(tmp_path):
    from amsforge.probes.recording import RecordingReader
    project,plan,policy=inputs(tmp_path)
    baseline,observed=tmp_path/'baseline',tmp_path/'observed'
    base=['simulate','--event-engine','python','--project',str(project),'--until-tick','2']
    assert main([*base,'--output-dir',str(baseline)]) == 0
    assert main([*base,'--probe-plan',str(plan),'--recording-policy',str(policy),'--output-dir',str(observed)]) == 0
    for name in ('model.ir.json','events.ndjson','assignments.ndjson','state.json'):
        assert (baseline/name).read_bytes() == (observed/name).read_bytes()
    reader=RecordingReader(observed)
    assert [(r.initialized,r.value) for r in reader.iter_observations()] == [(False,None),(True,0),(True,0),(True,1),(True,0)]
    assert dict(reader.metadata.provenance)['probe_plan_sha256'] == hashlib.sha256(plan.read_bytes()).hexdigest()
    block=json.loads((observed/'manifest.json').read_text())['probe_recording']
    assert block['artifacts']['probe-observations.ndjson.gz'] == reader.metadata.stream_sha256


@pytest.mark.parametrize('arguments', ['plan-only','policy-only','single-source'])
def test_recording_options_require_a_project_and_pair(tmp_path,arguments):
    project,plan,policy=inputs(tmp_path)
    command=['simulate','--event-engine','python','--output-dir',str(tmp_path/'output')]
    if arguments == 'single-source':
        command += [str(tmp_path/'source.vams'),'--probe-plan',str(plan),'--recording-policy',str(policy)]
    else:
        command += ['--project',str(project),*(['--probe-plan',str(plan)] if arguments=='plan-only' else ['--recording-policy',str(policy)])]
    assert main(command) == 2
    assert not (tmp_path/'output').exists()


def test_recording_failure_leaves_no_successful_run(tmp_path,monkeypatch):
    from amsforge.probes.recording.sink import RecordingSink
    project,plan,policy=inputs(tmp_path)
    def fail(self,record):
        raise OSError('compression failed')
    monkeypatch.setattr(RecordingSink,'append',fail)
    assert main(['simulate','--event-engine','python','--project',str(project),'--probe-plan',str(plan),'--recording-policy',str(policy),
                 '--output-dir',str(tmp_path/'output')]) == 1
    assert not (tmp_path/'output').exists()
    assert not list(tmp_path.glob('.output.amsforge-*'))


@pytest.mark.parametrize('phase',['write','finish'])
@pytest.mark.parametrize('concurrent_destination',[False,True])
def test_recording_io_failure_is_not_published(tmp_path,monkeypatch,phase,concurrent_destination):
    from amsforge.probes.recording.sink import RecordingSink
    project,plan,policy=inputs(tmp_path)
    output=tmp_path/'output'
    original_init=RecordingSink.__init__
    original_finish=RecordingSink.finish
    def fail():
        if concurrent_destination:
            output.mkdir();(output/'sentinel').write_bytes(b'keep')
        raise OSError('injected recording I/O failure')
    def initialize(self,*args,**kwargs):
        original_init(self,*args,**kwargs)
        if phase=='write':
            original_write=self._stream.write
            def write(content):
                original_write(content)
                fail()
            self._stream.write=write
    def finish(self):
        if phase=='finish':
            original_finish(self)
            fail()
        return original_finish(self)
    monkeypatch.setattr(RecordingSink,'__init__',initialize)
    monkeypatch.setattr(RecordingSink,'finish',finish)
    assert main(['simulate','--event-engine','python','--project',str(project),'--probe-plan',str(plan),'--recording-policy',str(policy),
                 '--output-dir',str(output)])==1
    assert not list(tmp_path.glob('.output.amsforge-*'))
    if concurrent_destination:assert list(output.iterdir())==[output/'sentinel'] and (output/'sentinel').read_bytes()==b'keep'
    else:assert not output.exists()


@pytest.mark.parametrize('concurrent_destination',[False,True])
def test_trace_batch_io_failure_is_not_published(tmp_path,monkeypatch,concurrent_destination):
    from amsforge.runtime.trace_sink import TraceSink
    project,plan,policy=inputs(tmp_path)
    output=tmp_path/'output'
    original_init=TraceSink.__init__
    def initialize(self,*args,**kwargs):
        original_init(self,*args,**kwargs)
        raw=self._stream
        class FailingStream:
            def __getattr__(self,name):return getattr(raw,name)
            def write(self,content):
                raw.write(content)
                if concurrent_destination:
                    output.mkdir();(output/'sentinel').write_bytes(b'keep')
                raise OSError('injected trace batch I/O failure')
        self._stream=FailingStream()
    monkeypatch.setattr(TraceSink,'__init__',initialize)
    assert main(['simulate','--event-engine','python','--project',str(project),'--probe-plan',str(plan),'--recording-policy',str(policy),
                 '--output-dir',str(output)])==1
    assert not list(tmp_path.glob('.output.amsforge-*'))
    if concurrent_destination:assert list(output.iterdir())==[output/'sentinel'] and (output/'sentinel').read_bytes()==b'keep'
    else:assert not output.exists()
