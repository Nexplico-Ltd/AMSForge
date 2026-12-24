# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Captured mixed-project inputs must survive transfer without rereading user files."""

import json
from pathlib import Path

import pytest

from amsforge.project import load_project
from amsforge.frontend.project_parser import parse_compilation_unit
from amsforge.project_job_protocol import capture_job, read_job_bundle, write_job_bundle


def test_recording_bundle_round_trip_and_tampered_role_pair(tmp_path):
    _,_,base=captured(tmp_path)
    job=capture_job(base.project,base.config_bytes,base.deck_bytes,None,None,base.until_tick,base.output,base.nonce,
        probe_plan_bytes=b'{"plan":1}',recording_policy_bytes=b'{"policy":2}',
        probe_plan_path=tmp_path/'plan.json',recording_policy_path=tmp_path/'policy.yaml')
    descriptor=write_job_bundle(tmp_path/'recorded-bundle',job)
    assert read_job_bundle(descriptor) == job
    data=json.loads(descriptor.read_bytes())
    assert data['schema_version'] == '1.3'
    data['inputs']['recording-policy']=None
    descriptor.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        read_job_bundle(descriptor)


def captured(tmp_path, *, with_profile=False):
    source = tmp_path / 'model.vams'
    source.write_text('module model; endmodule\n')
    project_path = tmp_path / 'project.json'
    project_path.write_text(json.dumps({'schema_version': '1.0', 'top': 'model',
                                        'sources': ['model.vams']}))
    project = load_project(project_path)
    job = capture_job(project, b'{"bridge":1}\n', b'.tran 1n 10n\n.end\n',
                      b'{"policy":1}\n', b'{"solver":1}\n' if with_profile else None,
                      100, tmp_path / 'output', 'nonce-123')
    return source, project_path, job


def test_bundle_round_trip_preserves_original_paths_and_bytes(tmp_path):
    source, project_path, job = captured(tmp_path, with_profile=True)
    descriptor = write_job_bundle(tmp_path / 'private', job)
    source.write_text('module changed; endmodule\n')
    project_path.write_text('{}')
    restored = read_job_bundle(descriptor)
    assert restored == job
    assert restored.project.sources[0].content == b'module model; endmodule\n'
    assert restored.project.sources[0].path == source.resolve()
    assert restored.project.manifest_path == project_path.resolve()
    assert restored.project.manifest_content != project_path.read_bytes()
    assert restored.output == tmp_path / 'output'
    assert restored.nonce == 'nonce-123'
    parsed = parse_compilation_unit(restored.project.sources[0].content.decode('utf-8'),
                                    str(restored.project.sources[0].path))
    assert parsed.modules[0].span.path == str(source.resolve())


def test_bundle_uses_captured_source_after_symlink_retarget(tmp_path):
    original = tmp_path / 'original.vams'
    original.write_text('module model; endmodule\n')
    replacement = tmp_path / 'replacement.vams'
    replacement.write_text('module replacement; endmodule\n')
    link = tmp_path / 'source.vams'
    link.symlink_to(original)
    project_path = tmp_path / 'project.json'
    project_path.write_text(json.dumps({'schema_version': '1.0', 'top': 'model',
                                        'sources': ['source.vams']}))
    project = load_project(project_path)
    job = capture_job(project, b'{}', b'.end', None, None, 1,
                      tmp_path / 'output', 'nonce-123')
    descriptor = write_job_bundle(tmp_path / 'private', job)
    link.unlink()
    link.symlink_to(replacement)
    original.write_text('module overwritten; endmodule\n')
    restored = read_job_bundle(descriptor)
    assert restored.project.sources[0].path == original.resolve()
    assert restored.project.sources[0].content == b'module model; endmodule\n'


def test_bundle_preserves_original_auxiliary_paths(tmp_path):
    _, _, job = captured(tmp_path)
    bridge = tmp_path / 'bridges.json'
    deck = tmp_path / 'deck.cir'
    job = capture_job(job.project, job.config_bytes, job.deck_bytes,
                      job.policy_bytes, job.solver_profile_bytes, job.until_tick,
                      job.output, job.nonce, config_path=bridge, deck_path=deck)
    restored = read_job_bundle(write_job_bundle(tmp_path / 'private', job))
    assert restored.config_path == bridge
    assert restored.deck_path == deck


@pytest.mark.parametrize('damage', ['changed-byte', 'missing-byte', 'duplicate-source',
                                    'path-escape', 'unknown-field', 'duplicate-key',
                                    'source-path-escape', 'inputs-symlink'])
def test_bundle_rejects_corrupt_or_ambiguous_input(tmp_path, damage):
    _, _, job = captured(tmp_path)
    descriptor = write_job_bundle(tmp_path / 'private', job)
    data = json.loads(descriptor.read_text())
    if damage == 'changed-byte':
        (descriptor.parent / data['inputs']['deck']['file']).write_bytes(b'changed')
    elif damage == 'missing-byte':
        (descriptor.parent / data['inputs']['deck']['file']).unlink()
    elif damage == 'duplicate-source':
        data['sources'].append(dict(data['sources'][0]))
    elif damage == 'path-escape':
        data['inputs']['deck']['file'] = '../escape'
    elif damage == 'unknown-field':
        data['unrecognized'] = True
    elif damage == 'duplicate-key':
        descriptor.write_text(descriptor.read_text().replace('"schema_version":',
                            '"schema_version":"1.0","schema_version":', 1))
    elif damage == 'source-path-escape':
        data['sources'][0]['path'] = str(tmp_path.parent / 'other.vams')
    elif damage == 'inputs-symlink':
        inputs = descriptor.parent / 'inputs'
        inputs.rename(descriptor.parent / 'stored')
        inputs.symlink_to(descriptor.parent / 'stored', target_is_directory=True)
    if damage not in ('changed-byte', 'missing-byte', 'duplicate-key', 'inputs-symlink'):
        descriptor.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        read_job_bundle(descriptor)


@pytest.mark.parametrize('engine',['python','rust'])
@pytest.mark.parametrize('recording',[False,True])
@pytest.mark.parametrize('measured',[False,True])
def test_engine_descriptor_roundtrip(tmp_path,engine,recording,measured):
    from dataclasses import replace
    from amsforge.performance.model import MeasurementRequest
    _,_,base=captured(tmp_path)
    job=replace(base,event_engine=engine,probe_plan_bytes=b'plan' if recording else None,
        recording_policy_bytes=b'policy' if recording else None,
        measurement_request=MeasurementRequest('instrumented','one') if measured else None)
    descriptor=write_job_bundle(tmp_path/'engine-bundle',job)
    data=json.loads(descriptor.read_bytes())
    assert data['schema_version']=='1.3' and data['event_engine']==engine
    assert read_job_bundle(descriptor)==job

@pytest.mark.parametrize('version',['1.0','1.1','1.2'])
def test_legacy_descriptor_keeps_python_engine(tmp_path,version):
    from dataclasses import replace
    from amsforge.performance.model import MeasurementRequest
    _,_,base=captured(tmp_path)
    job=replace(base,probe_plan_bytes=b'plan' if version=='1.1' else None,
        recording_policy_bytes=b'policy' if version=='1.1' else None,
        measurement_request=MeasurementRequest('instrumented','one') if version=='1.2' else None)
    path=write_job_bundle(tmp_path/'legacy',job);data=json.loads(path.read_bytes())
    data.pop('event_engine');data['schema_version']=version;path.write_text(json.dumps(data))
    assert read_job_bundle(path).event_engine=='python'
    data['event_engine']='rust';path.write_text(json.dumps(data))
    with pytest.raises(ValueError):read_job_bundle(path)

@pytest.mark.parametrize('engine',[None,True,'auto','unknown'])
def test_descriptor_rejects_unknown_engine(tmp_path,engine):
    _,_,job=captured(tmp_path)
    path=write_job_bundle(tmp_path/'bad-engine',job);data=json.loads(path.read_bytes())
    data['event_engine']=engine;path.write_text(json.dumps(data))
    with pytest.raises(ValueError):read_job_bundle(path)
