# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Validate terminal worker output before an atomic parent-owned publication."""

import hashlib
from fractions import Fraction
import json
from pathlib import Path
import re
import time
from typing import Callable

from amsforge.backends.ngspice.publish import _publish_new_directory
from amsforge.bridges.config import parse_bridge_config
from amsforge.runtime.physical_time import time_record
from amsforge.project_job_protocol import CapturedProjectJob
from amsforge.project_job_supervisor import WorkerOutcome


_DIGEST = re.compile(r'[0-9a-f]{64}')
_REQUIRED = frozenset((
    'manifest.json', 'model.ir.json', 'model.va', 'model.cir', 'model.osdi', 'origin-map.json',
    'openvaf.stdout', 'openvaf.stderr',
    'state.json', 'events.ndjson', 'assignments.ndjson',
    'synchronization.ndjson', 'sampled-voltages.ndjson', 'voltages.ndjson',
    'ngspice-messages.ndjson', 'testbench.cir', 'bridges.json',
))


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(f'invalid worker result: {message}')


def _sha(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _strict_json(path: Path) -> dict:
    def pairs(items):
        row = {}
        for key, value in items:
            _require(key not in row, f'{path.name}: duplicate key {key}')
            row[key] = value
        return row
    try:
        value = json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=pairs,
                           parse_constant=lambda value: _require(False, f'non-finite {value}'))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f'invalid worker result: {path.name}: {exc}') from exc
    _require(type(value) is dict, f'{path.name}: expected object')
    return value


def _validate_conditional_evidence(job, manifest, result, actual):
    config = parse_bridge_config(job.config_bytes.decode('utf-8'),
                                str(job.config_path or 'captured-bridges.json'))
    _require(manifest.get('until_seconds') == time_record(config.tick_period_seconds * job.until_tick)
             and manifest.get('tick_period_seconds') == time_record(config.tick_period_seconds)
             and manifest.get('max_step_seconds') == time_record(config.max_step_seconds),
             'captured execution timing')
    _require((result / 'model.osdi').stat().st_size > 0, 'empty compiled model')
    if config.d2a_endpoints or 'ngspice_discontinuity_capability' in manifest:
        from amsforge.backends.ngspice.discontinuity import validate_discontinuity_evidence
        from amsforge.backends.ngspice.shared import NgspiceLibraryError
        try:
            validate_discontinuity_evidence(manifest.get('ngspice_discontinuity_capability'),
                library_sha256=manifest['ngspice_shared_library_sha256'])
        except NgspiceLibraryError as exc:
            raise ValueError(f'invalid worker result: {exc}') from exc
    from amsforge.backends.ngspice.crossing import captured_crossing_endpoints, validate_crossing_refinement
    from amsforge.backends.ngspice.shared import NgspiceLibraryError
    endpoints=captured_crossing_endpoints(config)
    if endpoints or 'ngspice_crossing_refinement' in manifest:
        try:
            validate_crossing_refinement(manifest.get('ngspice_crossing_refinement'),
                library_sha256=manifest['ngspice_shared_library_sha256'], endpoints=endpoints)
        except NgspiceLibraryError as exc:
            raise ValueError(f'invalid worker result: {exc}') from exc
    if config.cross_endpoints or 'source_cross_events' in manifest or manifest.get('ir_schema_version')=='1.12':
        from amsforge.verification.source_cross import validate_saved_source_cross
        validate_saved_source_cross(result,expected_job=job)
    if job.solver_profile_bytes is not None:
        from amsforge.backends.ngspice.solver_evidence import validate_solver_evidence
        names = ('inputs/solver-profile.json', 'ngspice-runtime.cir', 'ngspice-solver-options.txt')
        _require(set(names) <= set(actual) and actual[names[0]] == _sha(job.solver_profile_bytes),
                 'missing or mismatched captured solver artifacts')
        validate_solver_evidence(manifest.get('ngspice_solver'),
            artifacts={name: (result / name).read_bytes() for name in names},
            original_deck=job.deck_bytes, max_step_seconds=config.max_step_seconds, save_none=True,source_cross=bool(config.cross_endpoints))
    else:
        _require('ngspice_solver' not in manifest, 'unexpected solver profile evidence')
    if config.cdr_observations:
        from amsforge.cdr_evidence import capture_cdr_inputs
        expected = capture_cdr_inputs(job.project, bridge_bytes=job.config_bytes,
            deck_bytes=job.deck_bytes, policy_bytes=job.policy_bytes,
            solver_profile_bytes=job.solver_profile_bytes)
        hashes = {name: _sha(content) for name, content in expected.items()}
        _require(manifest.get('cdr_input_evidence') == {'schema_version': '1.0', 'artifacts': hashes}
                 and all(actual.get(name) == digest for name, digest in hashes.items()),
                 'missing or mismatched captured CDR inputs')
        observations = manifest.get('cdr_observations')
        names = {'cdr-events.ndjson', 'cdr-vctrl.ndjson'}
        _require(type(observations) is dict and set(observations) == names and
                 all(name in actual and observations[name] == actual[name] and
                     (result / name).stat().st_size > 0 for name in names) and
                 manifest.get('cdr_observation_ui_seconds') == {'numerator': 1, 'denominator': 10**9}
                 and manifest['until_seconds'] == time_record(Fraction(4096, 10**9)),
                 'missing or inconsistent CDR observations')
    else:
        _require('cdr_input_evidence' not in manifest and 'cdr_observations' not in manifest,
                 'unexpected CDR evidence')


def validate_worker_result(job: CapturedProjectJob, outcome: WorkerOutcome,
                           result: Path, record: Path, *, native_identity=None,
                           prepared_bundle_sha256: str | None = None,
                           cosim_backend_kind: str | None = None,
                           prepared_build_identity=None) -> dict[str, object]:
    """Require a complete, fresh, self-consistent private mixed-project run."""
    _require(outcome.exit_code == 0 and not outcome.deadline_expired and
             not outcome.cancelled and outcome.descendants_reaped and
             not outcome.descendant_failure and time.monotonic() < outcome.deadline_monotonic,
             'worker did not finish safely before deadline')
    result, record = Path(result), Path(record)
    _require(result.is_dir() and not result.is_symlink() and
             record.is_file() and not record.is_symlink(), 'missing private result or record')
    terminal = _strict_json(record)
    _require(set(terminal) == {'schema_version', 'status', 'nonce', 'input_sha256',
                               'result_sha256'} and terminal['schema_version'] == '1.0' and
             terminal['status'] == 'success' and terminal['nonce'] == job.nonce,
             'terminal record identity')
    expected_input = {
        'project': job.project.manifest_sha256,
        'config': _sha(job.config_bytes),
        'deck': _sha(job.deck_bytes),
        'policy': _sha(job.policy_bytes) if job.policy_bytes is not None else None,
        'solver': _sha(job.solver_profile_bytes) if job.solver_profile_bytes is not None else None,
        'sources': {str(source.path): source.sha256 for source in job.project.sources},
    }
    if job.probe_plan_bytes is not None:
        expected_input.update({'probe-plan':_sha(job.probe_plan_bytes),'recording-policy':_sha(job.recording_policy_bytes)})
    _require(terminal['input_sha256'] == expected_input, 'captured input digests')
    hashes = terminal['result_sha256']
    _require(type(hashes) is dict and _REQUIRED <= set(hashes), 'missing required result artifact')
    actual = {}
    for path in result.rglob('*'):
        _require(not path.is_symlink() and (path.is_file() or path.is_dir()),
                 'symlink or unsupported artifact')
        if path.is_file():
            name = path.relative_to(result).as_posix()
            actual[name] = _hash_file(path)
    _require(set(actual) == set(hashes) and
             all(type(digest) is str and _DIGEST.fullmatch(digest) and
                 actual[name] == digest for name, digest in hashes.items()),
             'artifact inventory or digest')
    manifest = _strict_json(result / 'manifest.json')
    _require(manifest.get('schema_version') == '1.0' and
             manifest.get('status') == 'completed' and
             type(manifest.get('until_tick')) is int and
             manifest['until_tick'] == job.until_tick, 'manifest status or horizon')
    _require(manifest.get('project_path') == str(job.project.manifest_path) and
             manifest.get('project_sha256') == job.project.manifest_sha256 and
             manifest.get('sources') == [{'path': str(source.path), 'sha256': source.sha256}
                                         for source in job.project.sources] and
             manifest.get('bridges_sha256') == expected_input['config'] and
             manifest.get('testbench_sha256') == expected_input['deck'] and
             manifest.get('numerical_policy_sha256') == expected_input['policy'] and
             _hash_file(result / 'testbench.cir') == expected_input['deck'],
             'manifest input identity')
    if native_identity is not None:
        _require(job.event_engine == 'rust', 'native worker requires the Rust event engine')
        _validate_native_identity(manifest, result, actual, native_identity, prepared_bundle_sha256)
    else:
        if cosim_backend_kind is not None:
            _require(cosim_backend_kind in ('python','rust-hybrid') and
                     cosim_backend_kind == ('python' if job.event_engine == 'python' else 'rust-hybrid'),
                     'prepared backend/event engine mismatch')
            if prepared_build_identity is None:
                from amsforge.prepared_mixed.identity import build_identity
                prepared_build_identity=build_identity(cosim_backend_kind)
            identity=prepared_build_identity
            identity_bytes=(json.dumps(identity,sort_keys=True,indent=2,allow_nan=False)+'\n').encode('utf-8')
            block=manifest.get('cosim_backend')
            _require(type(block) is dict and set(block)=={'schema_version','kind','prepared_bundle_sha256','build_identity_sha256'}
                     and block=={'schema_version':'1.0','kind':cosim_backend_kind,
                        'prepared_bundle_sha256':prepared_bundle_sha256,'build_identity_sha256':_sha(identity_bytes)}
                     and actual.get('prepared-worker-identity.json')==_sha(identity_bytes)
                     and _strict_json(result/'prepared-worker-identity.json')==identity,
                     'prepared worker identity mismatch')
        if job.event_engine == 'rust':
            from amsforge.runtime.rust_core.provenance import validate_engine_block, runtime_identity
            block=validate_engine_block(manifest.get('event_engine'))
            _require(block==runtime_identity(), 'event engine identity mismatch')
        else:
            _require('event_engine' not in manifest, 'unexpected event engine evidence')
    digest = manifest.get('ngspice_shared_library_sha256')
    _require(type(digest) is str and _DIGEST.fullmatch(digest) is not None,
             'native library digest')
    storage = manifest.get('ngspice_storage_capability')
    _require(type(storage) is dict and storage.get('capability') ==
             'circuit-scoped-save-none-v2' and storage.get('library_sha256') == digest,
             'native storage capability')
    policy = manifest.get('ngspice_thread_policy')
    _require(type(policy) is dict and set(policy) == {
        'schema_version', 'command', 'requested', 'observed', 'setup_phase',
        'library_sha256', 'omp_num_threads_environment'} and
        policy['schema_version'] == '1.0' and policy['command'] == 'set num_threads=1' and
        type(policy['requested']) is int and policy['requested'] == 1 and
        type(policy['observed']) is int and policy['observed'] == 1 and
        policy['setup_phase'] == 'before_osdi_and_circuit_load' and
        policy['library_sha256'] == digest and
        (policy['omp_num_threads_environment'] is None or
         type(policy['omp_num_threads_environment']) is str),
        'native thread policy evidence')
    _validate_conditional_evidence(job, manifest, result, actual)
    from amsforge.probes.recording.project import validate_recording_result
    validate_recording_result(job, manifest, result, actual)
    _require(time.monotonic() < outcome.deadline_monotonic, 'validation exceeded the whole-job deadline')
    return manifest


def publish_worker_result(result: Path, output: Path, *, deadline: float,
                          clock: Callable[[], float] = time.monotonic) -> None:
    """Publish a validated directory only while the whole-job deadline remains."""
    if clock() >= deadline:
        raise ValueError('worker result reached the whole-job deadline')
    _publish_new_directory(Path(result), Path(output))


def _validate_native_identity(manifest, result, actual, selected, prepared_digest):
    from amsforge.runtime.rust_core.provenance import validate_engine_block
    _require(validate_engine_block(manifest.get('event_engine')) == selected.engine,
             'native executable/core identity mismatch')
    block = manifest.get('cosim_backend')
    _require(type(block) is dict and set(block) == {'schema_version','kind','prepared_bundle_sha256','build_identity_sha256'}
             and block['schema_version'] == '1.0' and block['kind'] == 'rust-native'
             and type(prepared_digest) is str and _DIGEST.fullmatch(prepared_digest)
             and block['prepared_bundle_sha256'] == prepared_digest
             and block['build_identity_sha256'] == actual.get('native-build-identity.json'),
             'native backend or prepared bundle identity mismatch')
    build = _strict_json(result / 'native-build-identity.json')
    _require(set(build) == set(selected.build) | {'linked_zlib','linked_ngspice'}
             and all(type(build[key]) is type(value) and build[key] == value for key,value in selected.build.items()),
             'native build identity differs from the selected executable')
    linked = build['linked_ngspice']
    _require(type(linked) is dict and set(linked) == {'library_path','library_sha256','capabilities'}
             and linked['library_path'] == manifest.get('ngspice_shared_library')
             and linked['library_sha256'] == manifest.get('ngspice_shared_library_sha256')
             and type(linked['capabilities']) is dict
             and linked['capabilities'].get('storage') == manifest.get('ngspice_storage_capability'),
             'native linked ngspice identity mismatch')
    expected_capabilities = {'storage': manifest.get('ngspice_storage_capability')}
    if 'ngspice_discontinuity_capability' in manifest:
        expected_capabilities['discontinuity'] = manifest['ngspice_discontinuity_capability']
    refinement = manifest.get('ngspice_crossing_refinement')
    source = manifest.get('source_cross_events')
    if refinement is not None:
        _require(type(refinement) is dict and 'capability' in refinement, 'invalid native crossing identity')
        expected_capabilities['crossing'] = refinement['capability']
    if source is not None:
        _require(type(source) is dict and 'capability' in source, 'invalid native source-cross identity')
        expected_capabilities['source_cross'] = source['capability']
        # Source monitors also consume the qualified crossing ABI even without A2D refinement.
        if refinement is None:
            expected_capabilities['crossing'] = linked['capabilities'].get('crossing')
    _require(set(linked['capabilities']) == set(expected_capabilities), 'native linked capability inventory mismatch')
    for kind, capability in linked['capabilities'].items():
        _require(type(capability) is dict and capability.get('library_sha256') == linked['library_sha256']
                 and capability == expected_capabilities[kind], 'native linked capability identity mismatch')
    if 'crossing' in linked['capabilities']:
        from amsforge.backends.ngspice.crossing import validate_crossing_evidence
        validate_crossing_evidence(linked['capabilities']['crossing'], library_sha256=linked['library_sha256'])
    codec = build['linked_zlib']
    _require(type(codec) is dict and set(codec) == {'library_path','library_sha256','version'}
             and type(codec['library_path']) is str and Path(codec['library_path']).is_absolute()
             and '..' not in Path(codec['library_path']).parts
             and type(codec['library_sha256']) is str and _DIGEST.fullmatch(codec['library_sha256'])
             and type(codec['version']) is str and bool(codec['version']),
             'native linked compression identity mismatch')
