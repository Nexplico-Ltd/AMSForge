# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Strict M8.1 evidence; availability never certifies source semantics."""
from dataclasses import asdict, dataclass
import hashlib
import json
from pathlib import Path, PurePosixPath
import re

MAX_BYTES = 8 * 1024 * 1024


@dataclass(frozen=True)
class InspectionCheck:
    id: str
    required: bool
    status: str
    code: str
    prerequisites: tuple[str, ...]
    evidence: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class InspectionReport:
    schema_version: str
    policy_version: str
    policy_sha256: str
    status: str
    identity: dict
    checks: tuple[InspectionCheck, ...]
    qualified_mappings: tuple[str, ...]


@dataclass(frozen=True)
class IdentitySnapshot:
    identity: dict
    checks: tuple[InspectionCheck, ...]
    content_hashes: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class ProbeOutcome:
    probe_id: str
    status: str
    code: str
    files: tuple[str, ...]


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result: raise ValueError('duplicate JSON key')
        result[key] = value
    return result


def read_json(data: bytes):
    if len(data) > MAX_BYTES: raise ValueError('JSON exceeds metadata limit')
    try:
        return json.loads(data.decode('utf-8'), object_pairs_hook=_object,
                          parse_constant=lambda _: (_ for _ in ()).throw(ValueError('nonfinite JSON')))
    except (UnicodeError, RecursionError) as exc:
        raise ValueError('invalid JSON') from exc


def canonical(value) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False) + '\n').encode()


def fields(value, names):
    if type(value) is not dict or set(value) != set(names): raise ValueError('invalid fields')


def text_value(value):
    if type(value) is not str or not value or '\x00' in value: raise ValueError('invalid text')
    return value


def digest(value):
    if type(value) is not str or re.fullmatch('[0-9a-f]{64}', value) is None: raise ValueError('invalid SHA-256')
    return value


def relative_file(value):
    text_value(value)
    p = PurePosixPath(value)
    if p.is_absolute() or '..' in p.parts or str(p) != value or '\\' in value or value == '.':
        raise ValueError('unsafe evidence path')
    return value


def empty_identity():
    return dict(library=None, header=None, record=None, lock=None, source=None,
                models=[], patches=[], composition=[], build=None)


def _file(value):
    fields(value, ('path', 'sha256'))
    text_value(value['path']); digest(value['sha256'])


def _identity(value):
    fields(value, empty_identity())
    if value['build'] is not None:
        expected = load_inspection_policy()['build']
        if value['build'] != expected: raise ValueError('unsupported build identity')
    for name in ('library', 'header', 'record', 'lock', 'source'):
        if value[name] is not None: _file(value[name])
    for name in ('models', 'patches', 'composition'):
        rows = value[name]
        if type(rows) is not list: raise ValueError('invalid file inventory')
        for row in rows: _file(row)
        paths = [r['path'] for r in rows]
        if paths != sorted(set(paths)): raise ValueError('noncanonical file inventory')


def parse_inspection_report(data: bytes) -> InspectionReport:
    try:
        p = read_json(data)
        fields(p, InspectionReport.__dataclass_fields__)
        if p['schema_version'] != '1.0' or p['policy_version'] != '1.0': raise ValueError('unsupported inspection version')
        digest(p['policy_sha256']); _identity(p['identity'])
        if p['qualified_mappings'] != []: raise ValueError('native mappings are not qualified')
        if type(p['checks']) is not list or not p['checks']: raise ValueError('empty checks')
        checks = []
        for row in p['checks']:
            fields(row, InspectionCheck.__dataclass_fields__)
            text_value(row['id']); text_value(row['code'])
            if type(row['required']) is not bool or row['status'] not in ('pass', 'fail', 'unavailable', 'not-run'):
                raise ValueError('invalid check status')
            deps, evidence = row['prerequisites'], row['evidence']
            if type(deps) is not list or any(type(d) is not str for d in deps) or len(set(deps)) != len(deps):
                raise ValueError('invalid prerequisites')
            if type(evidence) is not list: raise ValueError('invalid evidence')
            pairs = []
            for pair in evidence:
                if type(pair) is not list or len(pair) != 2: raise ValueError('invalid evidence pair')
                pairs.append((relative_file(pair[0]), digest(pair[1])))
            if len({n for n, _ in pairs}) != len(pairs): raise ValueError('duplicate evidence')
            checks.append(InspectionCheck(row['id'], row['required'], row['status'], row['code'], tuple(deps), tuple(pairs)))
        ids = {c.id for c in checks}
        if len(ids) != len(checks): raise ValueError('duplicate checks')
        previous = set()
        for check in checks:
            if not set(check.prerequisites) <= previous: raise ValueError('invalid prerequisite order')
            previous.add(check.id)
        expected = 'pass' if all(c.status == 'pass' for c in checks if c.required) else 'fail'
        if p['status'] != expected or not any(c.required for c in checks): raise ValueError('contradictory overall status')
        return InspectionReport(p['schema_version'], p['policy_version'], p['policy_sha256'], p['status'], p['identity'], tuple(checks), ())
    except (TypeError, KeyError, RecursionError) as exc:
        raise ValueError('invalid inspection evidence') from exc


def serialize_inspection_report(report: InspectionReport) -> bytes:
    raw = canonical(asdict(report))
    parse_inspection_report(raw)
    return raw


def load_inspection_policy() -> dict:
    return read_json(Path(__file__).with_name('inspection_policy.json').read_bytes())


def policy_digest() -> str:
    return hashlib.sha256(canonical(load_inspection_policy())).hexdigest()
