# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""The internal worker consumes captured inputs and records complete output."""

import hashlib
import json
import os

import pytest

from amsforge.project import load_project
from amsforge.project_job_protocol import capture_job, write_job_bundle
from amsforge.project_job_worker import run_job_worker
from amsforge import project_job_worker as worker_module
from tests.bridges.test_sampled_real import sampled_configuration


def test_worker_uses_captured_probe_inputs_after_source_files_change(tmp_path,monkeypatch):
    from dataclasses import replace
    from amsforge.project_job_protocol import read_job_bundle
    source,project_path,old_descriptor=fixture(tmp_path)
    plan=tmp_path/'plan.json'
    plan.write_bytes(b'{"plan":1}')
    policy=tmp_path/'policy.yaml'
    policy.write_bytes(b'schema_version: "1.0"\naccepted_analog_samples: false\n')
    job=replace(read_job_bundle(old_descriptor),probe_plan_bytes=plan.read_bytes(),recording_policy_bytes=policy.read_bytes(),
                probe_plan_path=plan,recording_policy_path=policy)
    descriptor=write_job_bundle(tmp_path/'recorded-bundle',job)
    plan.unlink();policy.unlink();source.write_text('changed');project_path.write_text('{}')
    def execute(project,config,output,**kwargs):
        assert project.sources[0].content == b'module model; endmodule\n'
        assert kwargs['probe_plan_bytes'] == b'{"plan":1}'
        assert kwargs['recording_policy_bytes'] == b'schema_version: "1.0"\naccepted_analog_samples: false\n'
        assert kwargs['recording_policy_path'] == policy
        output.mkdir();(output/'manifest.json').write_text('{"status":"completed"}')
    monkeypatch.setattr(worker_module,'_run_project_simulation_in_process',execute)
    read_fd,write_fd=os.pipe()
    try:
        assert run_job_worker(descriptor,tmp_path/'result',tmp_path/'record.json',read_fd) == 0
    finally:
        os.close(read_fd);os.close(write_fd)
    terminal=json.loads((tmp_path/'record.json').read_bytes())
    assert terminal['input_sha256']['probe-plan'] == hashlib.sha256(job.probe_plan_bytes).hexdigest()
    assert terminal['input_sha256']['recording-policy'] == hashlib.sha256(job.recording_policy_bytes).hexdigest()


def fixture(tmp_path):
    source = tmp_path / 'model.vams'
    source.write_text('module model; endmodule\n')
    project_path = tmp_path / 'project.json'
    project_path.write_text(json.dumps({'schema_version': '1.0', 'top': 'model',
                                        'sources': ['model.vams']}))
    config = sampled_configuration()
    config['module'] = 'model'
    job = capture_job(load_project(project_path), json.dumps(config).encode(), b'.tran 1n 10n\n.end\n',
                      None, None, 10, tmp_path / 'public', 'nonce-1')
    return source, project_path, write_job_bundle(tmp_path / 'bundle', job)


def test_worker_uses_captured_bytes_and_records_complete_private_result(tmp_path, monkeypatch):
    source, project_path, descriptor = fixture(tmp_path)
    source.write_text('module changed; endmodule')
    project_path.write_text('{}')
    result = tmp_path / 'private-result'
    record = tmp_path / 'record.json'

    def execute(project, config, output, **kwargs):
        assert project.sources[0].content == b'module model; endmodule\n'
        assert project.sources[0].path == source.resolve()
        assert project.manifest_path == project_path.resolve()
        assert kwargs['deck_bytes'] == b'.tran 1n 10n\n.end\n'
        assert kwargs['until_tick'] == 10
        assert callable(kwargs['adapter_factory'])
        output.mkdir()
        (output / 'manifest.json').write_text('{"status":"completed"}')
        (output / 'events.ndjson').write_text('row\n')

    monkeypatch.setattr(worker_module, '_run_project_simulation_in_process', execute)
    read_fd, write_fd = os.pipe()
    try:
        assert run_job_worker(descriptor, result, record, read_fd) == 0
    finally:
        os.close(read_fd)
        os.close(write_fd)
    data = json.loads(record.read_text())
    assert data['schema_version'] == '1.0'
    assert data['nonce'] == 'nonce-1'
    assert data['status'] == 'success'
    assert data['result_sha256']['events.ndjson'] == hashlib.sha256(b'row\n').hexdigest()
    assert data['input_sha256']['project']


def test_worker_hashes_trace_without_whole_file_read(tmp_path, monkeypatch):
    result = tmp_path / 'result'
    result.mkdir()
    (result / 'manifest.json').write_text('{}')
    (result / 'events.ndjson').write_text('row\n')
    original = type(result).read_bytes
    def bounded_read(path):
        if path.suffix == '.ndjson':
            raise AssertionError('worker materialized a whole trace')
        return original(path)
    monkeypatch.setattr(type(result), 'read_bytes', bounded_read)
    hashes = worker_module._artifact_hashes(result)
    assert hashes['events.ndjson'] == hashlib.sha256(b'row\n').hexdigest()


@pytest.mark.parametrize('failure', ['execution', 'corrupt-bundle', 'missing-pipe'])
def test_worker_failure_never_writes_terminal_success(tmp_path, monkeypatch, failure):
    _, _, descriptor = fixture(tmp_path)
    result = tmp_path / 'private-result'
    record = tmp_path / 'record.json'
    if failure == 'corrupt-bundle':
        descriptor.write_text('{}')
    if failure == 'execution':
        def fail(*args, **kwargs):
            result.mkdir()
            (result / 'partial').write_text('partial')
            raise RuntimeError('native callback failed')
        monkeypatch.setattr(worker_module, '_run_project_simulation_in_process', fail)
    read_fd, write_fd = os.pipe()
    try:
        fd = -1 if failure == 'missing-pipe' else read_fd
        with pytest.raises((RuntimeError, ValueError)):
            run_job_worker(descriptor, result, record, fd)
    finally:
        os.close(read_fd)
        os.close(write_fd)
    assert not record.exists()
    assert not result.exists()


@pytest.mark.parametrize('engine',['python','rust'])
def test_worker_passes_captured_engine(tmp_path,monkeypatch,engine):
    from dataclasses import replace
    from amsforge.project_job_protocol import read_job_bundle
    _,_,original=fixture(tmp_path)
    job=replace(read_job_bundle(original),event_engine=engine)
    descriptor=write_job_bundle(tmp_path/'engine-bundle',job)
    def execute(project,config,output,**kwargs):
        assert kwargs['event_engine']==engine
        output.mkdir();(output/'manifest.json').write_text('{"status":"completed"}')
    monkeypatch.setattr(worker_module,'_run_project_simulation_in_process',execute)
    read_fd,write_fd=os.pipe()
    try:assert run_job_worker(descriptor,tmp_path/'result',tmp_path/'record.json',read_fd)==0
    finally:os.close(read_fd);os.close(write_fd)
