# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Parent validation and atomic publication reject partial worker results."""

from dataclasses import replace
import hashlib
import json
from pathlib import Path
import time

import pytest

from amsforge.project_job_publish import validate_worker_result, publish_worker_result
from amsforge.project_job_supervisor import WorkerOutcome
from tests.backend.test_project_job_protocol import captured


def test_recording_requested_requires_complete_capture_evidence(tmp_path):
    job,outcome,result,record=fixture(tmp_path)
    job=replace(job,probe_plan_bytes=b'plan',recording_policy_bytes=b'policy')
    terminal=json.loads(record.read_bytes())
    terminal['input_sha256'].update({'probe-plan':sha(b'plan'),'recording-policy':sha(b'policy')})
    record.write_text(json.dumps(terminal))
    with pytest.raises(ValueError,match='probe recording'):
        validate_worker_result(job,outcome,result,record)


def test_prepared_python_backend_identity_is_bound_to_bundle_and_build(tmp_path):
    job,outcome,result,record=fixture(tmp_path)
    from amsforge.prepared_mixed.identity import build_identity
    identity=build_identity('python')
    content=(json.dumps(identity,sort_keys=True,indent=2,allow_nan=False)+'\n').encode()
    (result/'prepared-worker-identity.json').write_bytes(content)
    manifest=json.loads((result/'manifest.json').read_text())
    bundle='d'*64
    manifest['cosim_backend']={'schema_version':'1.0','kind':'python',
        'prepared_bundle_sha256':bundle,'build_identity_sha256':sha(content)}
    (result/'manifest.json').write_text(json.dumps(manifest))
    refresh_inventory(result,record)
    validate_worker_result(job,outcome,result,record,cosim_backend_kind='python',
                           prepared_bundle_sha256=bundle)


def test_prepared_backend_rejects_rehashed_build_identity_substitution(tmp_path):
    job,outcome,result,record=fixture(tmp_path)
    from amsforge.prepared_mixed.identity import build_identity
    identity=build_identity('python')
    content=(json.dumps(identity,sort_keys=True,indent=2,allow_nan=False)+'\n').encode()
    (result/'prepared-worker-identity.json').write_bytes(content)
    manifest=json.loads((result/'manifest.json').read_text())
    bundle='d'*64
    manifest['cosim_backend']={'schema_version':'1.0','kind':'python',
        'prepared_bundle_sha256':bundle,'build_identity_sha256':sha(content)}
    (result/'manifest.json').write_text(json.dumps(manifest))
    identity['amsforge_version']='0.0.0'
    (result/'prepared-worker-identity.json').write_text(json.dumps(identity))
    manifest['cosim_backend']['build_identity_sha256']=sha((result/'prepared-worker-identity.json').read_bytes())
    (result/'manifest.json').write_text(json.dumps(manifest))
    refresh_inventory(result,record)
    with pytest.raises(ValueError,match='prepared worker identity'):
        validate_worker_result(job,outcome,result,record,cosim_backend_kind='python',
                               prepared_bundle_sha256=bundle)


@pytest.mark.parametrize('kind,engine,evidence',[
    ('rust-hybrid','rust',None),
    ('python','python',{'schema_version':'2.0','engine':'rust','implementation':'forged'}),
])
def test_prepared_backend_does_not_bypass_event_engine_evidence(tmp_path,kind,engine,evidence):
    from dataclasses import replace
    from amsforge.prepared_mixed.identity import build_identity
    job,outcome,result,record=fixture(tmp_path)
    job=replace(job,event_engine=engine)
    identity=build_identity(kind)
    content=(json.dumps(identity,sort_keys=True,indent=2,allow_nan=False)+'\n').encode()
    (result/'prepared-worker-identity.json').write_bytes(content)
    manifest=json.loads((result/'manifest.json').read_text())
    bundle='e'*64
    manifest['cosim_backend']={'schema_version':'1.0','kind':kind,
        'prepared_bundle_sha256':bundle,'build_identity_sha256':sha(content)}
    if evidence is not None:
        manifest['event_engine']=evidence
    (result/'manifest.json').write_text(json.dumps(manifest))
    refresh_inventory(result,record)
    with pytest.raises(ValueError):
        validate_worker_result(job,outcome,result,record,cosim_backend_kind=kind,
                               prepared_bundle_sha256=bundle)


def sha(content):
    return hashlib.sha256(content).hexdigest()


def fixture(tmp_path, *, with_profile=False, cdr=False):
    _, _, job = captured(tmp_path)
    from amsforge.bridges.config import parse_bridge_config
    from amsforge.project import load_project
    from amsforge.project_job_protocol import capture_job
    from amsforge.runtime.physical_time import time_record
    from tests.bridges.test_sampled_real import sampled_configuration
    root = Path(__file__).parents[2] / 'benchmarks/cdr'
    if cdr:
        job = capture_job(load_project(root / 'project.json'),
            (root / 'bridges.json').read_bytes(), (root / 'testbench.cir').read_bytes(),
            job.policy_bytes, None, 4096000000, job.output, job.nonce)
    else:
        data = sampled_configuration()
        data['module'] = job.project.top
        for key in ('a2d', 'd2a'):
            data['bridges'][key] = []
            data['backends']['ngspice'][key] = []
        job = replace(job, config_bytes=json.dumps(data).encode())
    if with_profile:
        job = replace(job, solver_profile_bytes=(root / 'execution/solver-nominal.json').read_bytes())
    config = parse_bridge_config(job.config_bytes.decode(), 'captured.json')
    result = tmp_path / 'private-result'
    result.mkdir()
    digest = 'a' * 64
    manifest = {
        'schema_version': '1.0', 'status': 'completed', 'until_tick': job.until_tick,
        'until_seconds': time_record(config.tick_period_seconds * job.until_tick),
        'tick_period_seconds': time_record(config.tick_period_seconds),
        'max_step_seconds': time_record(config.max_step_seconds),
        'project_path': str(job.project.manifest_path), 'project_sha256': job.project.manifest_sha256,
        'sources': [{'path': str(s.path), 'sha256': s.sha256} for s in job.project.sources],
        'bridges_sha256': sha(job.config_bytes), 'testbench_sha256': sha(job.deck_bytes),
        'numerical_policy_sha256': sha(job.policy_bytes),
        'ngspice_shared_library_sha256': digest,
        'ngspice_storage_capability': {'capability': 'circuit-scoped-save-none-v2',
                                       'library_sha256': digest},
        'ngspice_thread_policy': {'schema_version': '1.0', 'command': 'set num_threads=1',
                                  'requested': 1, 'observed': 1,
                                  'setup_phase': 'before_osdi_and_circuit_load',
                                  'library_sha256': digest,
                                  'omp_num_threads_environment': None},
    }
    (result / 'manifest.json').write_text(json.dumps(manifest))
    for name in ('model.ir.json', 'model.va', 'model.cir', 'model.osdi', 'origin-map.json', 'state.json',
                 'openvaf.stdout', 'openvaf.stderr',
                 'events.ndjson', 'assignments.ndjson', 'synchronization.ndjson',
                 'sampled-voltages.ndjson', 'voltages.ndjson', 'ngspice-messages.ndjson',
                 'testbench.cir', 'bridges.json'):
        (result / name).write_bytes(job.deck_bytes if name == 'testbench.cir' else b'fixture\n')
    if with_profile:
        from amsforge.backends.ngspice.runtime_deck import prepare_runtime_deck
        from amsforge.backends.ngspice.solver_evidence import build_solver_evidence
        from amsforge.backends.ngspice.solver_profile import parse_solver_profile
        deck = prepare_runtime_deck(job.deck_bytes, max_step_seconds=config.max_step_seconds,
            save_none=True, precision=parse_solver_profile(job.solver_profile_bytes))
        block, artifacts = build_solver_evidence(job.solver_profile_bytes, deck,
            b'reltol = 1e-6\nabstol = 1e-12\nvntol = 1e-9\n')
        manifest['ngspice_solver'] = block
        for name, content in artifacts.items():
            path = result / name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(content)
    if cdr:
        from amsforge.cdr_evidence import capture_cdr_inputs
        from amsforge.backends.ngspice.discontinuity import _IDENTITY
        from tests.backend.crossing_evidence import evidence
        manifest['ngspice_crossing_refinement']=evidence(digest)
        manifest['ngspice_discontinuity_capability'] = {
            **_IDENTITY, 'library_sha256': digest, 'manifest_sha256': 'b' * 64}
        artifacts = capture_cdr_inputs(job.project, bridge_bytes=job.config_bytes,
            deck_bytes=job.deck_bytes, policy_bytes=job.policy_bytes,
            solver_profile_bytes=job.solver_profile_bytes)
        manifest['cdr_input_evidence'] = {'schema_version': '1.0',
            'artifacts': {name: sha(content) for name, content in artifacts.items()}}
        for name, content in artifacts.items():
            path = result / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        manifest['cdr_observations'] = {}
        manifest['cdr_observation_ui_seconds'] = {'numerator': 1, 'denominator': 10**9}
        for name in ('cdr-events.ndjson', 'cdr-vctrl.ndjson'):
            (result / name).write_bytes(b'fixture\n')
            manifest['cdr_observations'][name] = sha(b'fixture\n')
    (result / 'manifest.json').write_text(json.dumps(manifest))
    record = tmp_path / 'record.json'
    row = {'schema_version': '1.0', 'status': 'success', 'nonce': job.nonce,
           'input_sha256': {'project': job.project.manifest_sha256,
                            'config': sha(job.config_bytes), 'deck': sha(job.deck_bytes),
                            'policy': sha(job.policy_bytes),
                            'solver': sha(job.solver_profile_bytes) if with_profile else None,
                            'sources': {str(s.path): s.sha256 for s in job.project.sources}},
           'result_sha256': {p.relative_to(result).as_posix(): sha(p.read_bytes())
                             for p in result.rglob('*') if p.is_file()}}
    record.write_text(json.dumps(row))
    deadline = time.monotonic() + 10
    outcome = WorkerOutcome(0, False, True, False, False, deadline, .1,
                            100, 100, 0, 200, .1, .1, .2)
    return job, outcome, result, record


def refresh_inventory(result, record):
    row = json.loads(record.read_text())
    row['result_sha256'] = {p.relative_to(result).as_posix(): sha(p.read_bytes())
                           for p in result.rglob('*') if p.is_file()}
    record.write_text(json.dumps(row))


@pytest.mark.parametrize('damage', ['model.osdi', 'solver-block', 'solver-profile',
    'solver-readback', 'solver-runtime', 'cdr-inputs', 'cdr-observations', 'cdr-observation-file'])
def test_self_consistent_inventory_cannot_hide_missing_execution_evidence(tmp_path, damage):
    job, outcome, result, record = fixture(tmp_path, with_profile=True,
        cdr=damage.startswith('cdr'))
    manifest = json.loads((result / 'manifest.json').read_text())
    if damage == 'model.osdi':
        (result / damage).unlink()
    elif damage == 'solver-block':
        del manifest['ngspice_solver']
    elif damage == 'solver-profile':
        (result / 'inputs/solver-profile.json').unlink()
    elif damage == 'solver-readback':
        (result / 'ngspice-solver-options.txt').write_bytes(b'reltol = 8\n')
        manifest['ngspice_solver']['artifacts']['ngspice-solver-options.txt'] = sha(b'reltol = 8\n')
    elif damage == 'solver-runtime':
        (result / 'ngspice-runtime.cir').write_bytes(b'wrong\n')
        manifest['ngspice_solver']['artifacts']['ngspice-runtime.cir'] = sha(b'wrong\n')
    elif damage == 'cdr-inputs':
        del manifest['cdr_input_evidence']
    elif damage == 'cdr-observations':
        del manifest['cdr_observations']
    else:
        (result / 'cdr-vctrl.ndjson').unlink()
        del manifest['cdr_observations']['cdr-vctrl.ndjson']
    (result / 'manifest.json').write_text(json.dumps(manifest))
    refresh_inventory(result, record)
    with pytest.raises(ValueError):
        validate_worker_result(job, outcome, result, record)


@pytest.mark.parametrize('cdr', [False, True])
def test_complete_conditional_evidence_validates(tmp_path, cdr):
    job, outcome, result, record = fixture(tmp_path, with_profile=True, cdr=cdr)
    assert validate_worker_result(job, outcome, result, record)['status'] == 'completed'


def test_complete_result_validates_then_publishes(tmp_path):
    job, outcome, result, record = fixture(tmp_path)
    validated = validate_worker_result(job, outcome, result, record)
    assert validated['status'] == 'completed'
    publish_worker_result(result, job.output, deadline=outcome.deadline_monotonic)
    assert (job.output / 'manifest.json').exists()


def test_result_validation_hashes_traces_without_whole_file_reads(tmp_path, monkeypatch):
    job, outcome, result, record = fixture(tmp_path)
    original = type(result).read_bytes
    def bounded_read(path):
        if path.suffix == '.ndjson':
            raise AssertionError('trace validation materialized a whole file')
        return original(path)
    monkeypatch.setattr(type(result), 'read_bytes', bounded_read)
    assert validate_worker_result(job, outcome, result, record)['status'] == 'completed'


@pytest.mark.parametrize('damage', ['nonce', 'exit', 'deadline', 'descendant', 'hash',
                                    'manifest', 'missing-trace', 'symlink', 'missing-policy',
                                    'unknown-record', 'unlisted-file'])
def test_invalid_result_never_publishes(tmp_path, damage):
    job, outcome, result, record = fixture(tmp_path)
    row = json.loads(record.read_text())
    if damage == 'nonce': row['nonce'] = 'stale'
    elif damage == 'exit': outcome = replace(outcome, exit_code=1)
    elif damage == 'deadline': outcome = replace(outcome, deadline_expired=True)
    elif damage == 'descendant': outcome = replace(outcome, descendant_failure=True)
    elif damage == 'hash': (result / 'events.ndjson').write_text('changed')
    elif damage == 'manifest':
        manifest = json.loads((result / 'manifest.json').read_text())
        manifest['status'] = 'partial'
        (result / 'manifest.json').write_text(json.dumps(manifest))
        row['result_sha256']['manifest.json'] = sha((result / 'manifest.json').read_bytes())
    elif damage == 'missing-trace': (result / 'events.ndjson').unlink()
    elif damage == 'symlink':
        (result / 'events.ndjson').unlink()
        (result / 'events.ndjson').symlink_to(result / 'manifest.json')
    elif damage == 'missing-policy':
        manifest = json.loads((result / 'manifest.json').read_text())
        del manifest['ngspice_thread_policy']
        (result / 'manifest.json').write_text(json.dumps(manifest))
        row['result_sha256']['manifest.json'] = sha((result / 'manifest.json').read_bytes())
    elif damage == 'unknown-record': row['extra'] = True
    elif damage == 'unlisted-file': (result / 'extra').write_text('extra')
    record.write_text(json.dumps(row))
    with pytest.raises((ValueError, OSError)):
        validate_worker_result(job, outcome, result, record)
    assert not job.output.exists()


def test_exact_deadline_and_concurrent_destination_preserve_existing_output(tmp_path):
    job, outcome, result, record = fixture(tmp_path)
    validate_worker_result(job, outcome, result, record)
    with pytest.raises(ValueError):
        publish_worker_result(result, job.output, deadline=1, clock=lambda: 1)
    job.output.mkdir()
    (job.output / 'sentinel').write_text('keep')
    with pytest.raises(OSError):
        publish_worker_result(result, job.output, deadline=2, clock=lambda: 1)
    assert (job.output / 'sentinel').read_text() == 'keep'
    assert result.exists()


@pytest.mark.parametrize('damage', ['missing', 'node', 'bridge', 'threshold', 'hysteresis', 'extra'])
def test_model_output_publication_requires_captured_crossing_inventory(tmp_path, damage):
    from tests.backend.crossing_evidence import evidence
    job, outcome, result, record=fixture(tmp_path, cdr=True)
    path=result/'manifest.json';manifest=json.loads(path.read_text())
    block=evidence(manifest['ngspice_shared_library_sha256'])
    if damage=='missing':manifest.pop('ngspice_crossing_refinement', None)
    else:
        if damage=='node':block['endpoints'][0]['node']='phase'
        elif damage=='bridge':block['endpoints'][0]['bridge_id']='sliced_bit'
        elif damage=='threshold':block['endpoints'][0]['threshold_volts']=1.
        elif damage=='hysteresis':block['endpoints'][0]['hysteresis_volts']=.2
        else:block['endpoints'].append({**block['endpoints'][0], 'bridge_id':'other'})
        manifest['ngspice_crossing_refinement']=block
    path.write_text(json.dumps(manifest));refresh_inventory(result, record)
    with pytest.raises(ValueError, match='crossing'):
        validate_worker_result(job, outcome, result, record)


@pytest.mark.parametrize('requested,returned',[('rust',None),('python','rust'),('rust','wrong-digest')])
def test_worker_engine_must_match_request(tmp_path,monkeypatch,requested,returned):
    from amsforge.runtime.rust_core import provenance
    job,outcome,result,record=fixture(tmp_path)
    job=replace(job,event_engine=requested)
    expected=dict(schema_version='1.0',engine='rust',distribution_version='0.4.0',protocol_version=4,extension_sha256='a'*64)
    monkeypatch.setattr(provenance,'runtime_identity',lambda:expected)
    manifest=json.loads((result/'manifest.json').read_bytes())
    if returned is not None:manifest['event_engine']={**expected,'extension_sha256':('b'*64 if returned=='wrong-digest' else 'a'*64)}
    (result/'manifest.json').write_text(json.dumps(manifest))
    terminal=json.loads(record.read_bytes());terminal['result_sha256']['manifest.json']=sha((result/'manifest.json').read_bytes());record.write_text(json.dumps(terminal))
    with pytest.raises(ValueError,match='engine'):validate_worker_result(job,outcome,result,record)
