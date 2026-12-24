# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Strict, independent evidence for the repository native-lowering experiment."""
from __future__ import annotations

from dataclasses import asdict, dataclass
import json
import re
from pathlib import Path

from amsforge.frontend.source import SourceSpan


@dataclass(frozen=True)
class NativeIdentity:
    library_path: str
    library_sha256: str
    model_hashes: tuple[tuple[str, str], ...]
    revision: str
    configure_args: tuple[str, ...]


@dataclass(frozen=True)
class ProbeResult:
    name: str
    status: str
    obligations: tuple[str, ...]
    artifact_hashes: tuple[tuple[str, str], ...]
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class CapabilityEvidence:
    identity: NativeIdentity
    probes: tuple[ProbeResult, ...]
    observation_fields: tuple[str, ...]


@dataclass(frozen=True)
class NativeDiagnostic:
    code: str
    message: str
    span: SourceSpan | None = None
    config_path: str | None = None
    pointer: str | None = None


@dataclass(frozen=True)
class NativeEligibility:
    eligible: bool
    diagnostics: tuple[NativeDiagnostic, ...]


@dataclass(frozen=True)
class NativeSourceMap:
    ir_id: str | None
    bridge_id: str | None
    span: SourceSpan | None
    origin_id: str | None
    native_name: str


@dataclass(frozen=True)
class NativeArtifacts:
    files: tuple[tuple[str, bytes], ...]
    source_map: tuple[NativeSourceMap, ...]
    identity: NativeIdentity


@dataclass(frozen=True)
class ExperimentInputs:
    source_path: str
    source_bytes: bytes
    bridge_path: str
    bridge_bytes: bytes
    deck_path: str
    deck_bytes: bytes
    until_tick: int
    library_path: Path
    output_dir: Path


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f'duplicate evidence key: {key}')
        result[key] = value
    return result


def _constant(value):
    raise ValueError(f'nonfinite JSON constant: {value}')


def _fields(value, expected):
    if type(value) is not dict or set(value) != set(expected):
        raise ValueError('invalid evidence fields')


def _text(value):
    if type(value) is not str or not value or '\x00' in value:
        raise ValueError('evidence text must be nonempty and NUL-free')
    return value


def _strings(value):
    if type(value) is not list:
        raise ValueError('expected evidence array')
    result = tuple(_text(item) for item in value)
    if len(result) != len(set(result)):
        raise ValueError('duplicate evidence item')
    return result


def _hashes(value):
    if type(value) is not list:
        raise ValueError('expected hash array')
    result = []
    for item in value:
        if type(item) is not list or len(item) != 2:
            raise ValueError('expected name/digest pair')
        name, digest = map(_text, item)
        if re.fullmatch('[0-9a-f]{64}', digest) is None:
            raise ValueError('invalid SHA-256')
        result.append((name, digest))
    if len({name for name, _ in result}) != len(result):
        raise ValueError('duplicate hash name')
    return tuple(result)


def parse_capability(data: bytes) -> CapabilityEvidence:
    """Reject malformed or future evidence; hashes describe provenance, not trust."""
    try:
        payload = json.loads(data.decode('utf-8'), object_pairs_hook=_object,
                             parse_constant=_constant)
        _fields(payload, ('schema_version', 'identity', 'probes', 'observation_fields'))
        if payload['schema_version'] != '1.0':
            raise ValueError('unsupported capability schema')
        ident = payload['identity']
        _fields(ident, NativeIdentity.__dataclass_fields__)
        path = _text(ident['library_path'])
        digest = _hashes([[path, ident['library_sha256']]])[0][1]
        revision = _text(ident['revision'])
        if re.fullmatch('[0-9a-f]{40}', revision) is None:
            raise ValueError('invalid native revision')
        identity = NativeIdentity(path, digest, _hashes(ident['model_hashes']),
                                  revision, _strings(ident['configure_args']))
        if type(payload['probes']) is not list:
            raise ValueError('expected probe array')
        probes = []
        for probe in payload['probes']:
            _fields(probe, ProbeResult.__dataclass_fields__)
            name = _text(probe['name'])
            if probe['status'] not in ('pass', 'fail', 'unavailable'):
                raise ValueError('invalid probe status')
            probes.append(ProbeResult(name, probe['status'], _strings(probe['obligations']),
                _hashes(probe['artifact_hashes']), _strings(probe['reasons'])))
        if len({probe.name for probe in probes}) != len(probes):
            raise ValueError('duplicate probe name')
        return CapabilityEvidence(identity, tuple(probes), _strings(payload['observation_fields']))
    except (UnicodeError, TypeError, KeyError, RecursionError) as exc:
        raise ValueError(f'invalid capability evidence: {exc}') from exc


def serialize_capability(evidence: CapabilityEvidence) -> bytes:
    payload = {'schema_version': '1.0', **asdict(evidence)}
    raw = (json.dumps(payload, sort_keys=True, separators=(',', ':'), allow_nan=False) + '\n').encode()
    parse_capability(raw)
    return raw
