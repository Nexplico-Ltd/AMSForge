# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Project recording preparation and complete staged artifact publication."""
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
from amsforge.probes.codec import read_probe_artifact
from amsforge.probes.capability import build_probe_environment
from .model import RecordingError, RecordingMetadata
from .policy import parse_recording_policy, strict_document
from .prepare import prepare_recording
from .codec import render_recording_metadata, OPERATIONS
from .reader import RecordingReader, file_digest


def prepare_saved_recording(context, *, plan_bytes, policy_bytes, deck_bytes, horizon,
                            plan_path=None, policy_path=None):
    if (plan_bytes is None) != (policy_bytes is None):
        raise RecordingError('RECORDING_INPUT', 'Probe plan and recording policy are required together.')
    if plan_bytes is None:
        return None
    root = strict_document(plan_bytes, format='json', source_path=str(plan_path or '<captured-plan>'))
    kind = root.get('_type') if type(root) is dict else None
    if kind == 'ValidationResult':
        result = read_probe_artifact(plan_bytes, artifact_kind='result')
        if result.status != 'valid':
            raise RecordingError('RECORDING_PLAN', 'A valid probe plan is required for recording.')
        plan = result.probe_plan
    elif kind == 'ValidatedProbePlan':
        plan = read_probe_artifact(plan_bytes, artifact_kind='validated-plan')
    else:
        raise RecordingError('RECORDING_PLAN', 'A validated plan or valid result is required.')
    format = 'yaml' if Path(str(policy_path or '')).suffix.casefold() in ('.yaml', '.yml') else 'json'
    policy = parse_recording_policy(policy_bytes, format=format, source_path=str(policy_path or '<captured-recording-policy>'))
    prepared = prepare_recording(context, plan, policy,
                                 environment=build_probe_environment(context, deck_bytes=deck_bytes), horizon=horizon)
    if prepared.analog_bindings:
        from amsforge.backends.ngspice.probe_recording import resolve_recording_voltages
        prepared = replace(prepared, analog_bindings=resolve_recording_voltages(context, prepared, deck_bytes=deck_bytes))
    return prepared


def finish_project_recording(stage, prepared, sink, manifest, *, plan_bytes, policy_bytes, tick_period=None):
    stream = Path(stage) / 'probe-observations.ndjson.gz'
    os.replace(sink.finish(), stream)
    counts = {(sid, acquisition): count for sid, acquisition, count in sink.counts}
    for signal in prepared.signals:
        for acquisition in OPERATIONS[signal.operation]:
            if signal.operation == 'voltage' and (
                acquisition == 'accepted_analog' and not prepared.policy.accepted_analog_samples or
                acquisition == 'requested_analog' and not (prepared.policy.requested_times or prepared.policy.requested_grid)):
                continue
            counts.setdefault((signal.signal_id, acquisition), 0)
    provenance = (('project_sha256', manifest['project_sha256']),
                  ('probe_plan_sha256', hashlib.sha256(plan_bytes).hexdigest()),
                  ('recording_policy_sha256', hashlib.sha256(policy_bytes).hexdigest()),
                  ('execution_identity', json.dumps(manifest, sort_keys=True, separators=(',', ':'), allow_nan=False)))
    evidence = [('event_commit_contract', 'passive-commit-v1'), ('bridge_transfer_contract', 'passive-transfer-v1')]
    if prepared.analog_bindings:
        evidence.append(('native_contract', 'raw-CKTdump-after-accept-v1'))
    metadata = RecordingMetadata(prepared.signals, prepared.plan, prepared.policy, provenance,
        stream.name, file_digest(stream), sink.total_count,
        tuple((sid, acquisition, count) for (sid, acquisition), count in sorted(counts.items())),
        tick_period=tick_period, capture_evidence=tuple(evidence))
    content = render_recording_metadata(metadata)
    if len(content) > 16 * 1024 * 1024:
        raise RecordingError('RECORDING_ARTIFACT', 'Recording metadata exceeds 16 MiB.')
    (Path(stage) / 'probe-recording.json').write_bytes(content)
    # The manifest is written after this staged read, so it cannot be cross-checked yet.
    for _ in RecordingReader(stage, require_manifest=False).iter_observations():
        pass
    manifest['probe_recording'] = {'schema_version': '1.0', 'fingerprint': prepared.fingerprint,
        'probe_plan_sha256': hashlib.sha256(plan_bytes).hexdigest(),
        'recording_policy_sha256': hashlib.sha256(policy_bytes).hexdigest(),
        'artifacts': {'probe-recording.json': hashlib.sha256(content).hexdigest(), stream.name: metadata.stream_sha256}}


def validate_recording_result(job, manifest, result, actual):
    def require(condition, message):
        if not condition:
            raise ValueError('invalid worker result: probe recording ' + message)
    names = {'probe-recording.json', 'probe-observations.ndjson.gz'}
    if job.probe_plan_bytes is None:
        require('probe_recording' not in manifest and not names.intersection(actual), 'was not requested')
        return
    block = manifest.get('probe_recording')
    require(type(block) is dict and set(block) == {'schema_version', 'fingerprint', 'probe_plan_sha256', 'recording_policy_sha256', 'artifacts'},
            'evidence is missing or malformed')
    require(block['schema_version'] == '1.0' and type(block['artifacts']) is dict and set(block['artifacts']) == names
            and all(name in actual and actual[name] == block['artifacts'][name] for name in names), 'artifact integrity mismatch')
    require(block['probe_plan_sha256'] == hashlib.sha256(job.probe_plan_bytes).hexdigest()
            and block['recording_policy_sha256'] == hashlib.sha256(job.recording_policy_bytes).hexdigest(), 'captured input mismatch')
    from amsforge.bridges.config import parse_bridge_config
    from amsforge.elaboration import elaborate_project
    from amsforge.ir.build_project import build_project_ir
    from amsforge.probes.inventory import ProbeContext
    config = parse_bridge_config(job.config_bytes.decode('utf-8'), str(job.config_path or '<captured-bridges>'))
    design = elaborate_project(job.project)
    context = ProbeContext(design, build_project_ir(design, config), config)
    prepared = prepare_saved_recording(context, plan_bytes=job.probe_plan_bytes, policy_bytes=job.recording_policy_bytes,
        deck_bytes=job.deck_bytes, horizon=config.tick_period_seconds*job.until_tick,
        plan_path=job.probe_plan_path, policy_path=job.recording_policy_path)
    reader = RecordingReader(result)
    metadata = reader.metadata
    require(metadata.plan.fingerprint == prepared.plan.fingerprint and metadata.signals == prepared.signals
            and metadata.policy == prepared.policy and block['fingerprint'] == prepared.fingerprint
            and metadata.tick_period == config.tick_period_seconds, 'plan, policy or timing mismatch')
    provenance = dict(metadata.provenance)
    require(provenance.get('project_sha256') == job.project.manifest_sha256
            and provenance.get('probe_plan_sha256') == block['probe_plan_sha256']
            and provenance.get('recording_policy_sha256') == block['recording_policy_sha256'], 'provenance mismatch')
    identity = strict_document(provenance.get('execution_identity', '').encode(), format='json', source_path='recording execution identity')
    keys = ('project_path', 'project_sha256', 'sources', 'bridges_sha256', 'testbench_sha256',
            'numerical_policy_sha256', 'openvaf', 'ngspice', 'ngspice_shared_library_sha256', 'ngspice_storage_capability')
    require(type(identity) is dict and all(key in identity and identity[key] == manifest.get(key) for key in keys), 'execution identity mismatch')
    for _ in reader.iter_observations():
        pass
