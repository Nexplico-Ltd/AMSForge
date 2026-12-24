# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Strict prepared metadata codec; filesystem ownership is a separate boundary."""
from dataclasses import asdict, fields
from fractions import Fraction
import json
import math
import re
from .model import PreparedAsset, PreparedDescriptor, PreparedReferences
from amsforge.runtime.rust_core.physical_wire import encode_time, decode_time

MAX_DESCRIPTOR_BYTES=16*1024*1024
_ROLES=frozenset(('source','project','bridges','deck','policy','solver','probe-plan','recording-policy','prepared'))
_DIGEST=re.compile(r'[0-9a-f]{64}\Z')


def _fail(message):
    raise ValueError('invalid prepared mixed descriptor: '+message)


def _pairs(items):
    result={}
    for key,value in items:
        if key in result:_fail('duplicate JSON key '+key)
        result[key]=value
    return result


def _constant(value):
    _fail('nonfinite JSON number')


def _float(value):
    number=float(value)
    if not math.isfinite(number):_fail('nonfinite JSON number')
    return number


def strict_json(content: bytes):
    if type(content) is not bytes:_fail('expected UTF-8 bytes')
    try:
        return json.loads(content.decode('utf-8'),object_pairs_hook=_pairs,
                          parse_constant=_constant,parse_float=_float)
    except (UnicodeError,json.JSONDecodeError,RecursionError) as exc:
        raise ValueError('invalid prepared mixed JSON') from exc


def canonical_json(value: object) -> bytes:
    try:
        return (json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)+'\n').encode('utf-8')
    except (UnicodeError,TypeError,ValueError,RecursionError) as exc:
        raise ValueError('invalid prepared mixed JSON value') from exc


def _shape(value,keys):
    if type(value) is not dict or set(value)!=set(keys):_fail('unexpected object fields')


def _text(value):
    if type(value) is not str or not value or '\x00' in value:_fail('expected nonempty text')
    try:value.encode('utf-8')
    except UnicodeError as exc:raise ValueError('invalid prepared UTF-8 text') from exc
    return value


def safe_asset_path(value: object) -> str:
    value=_text(value)
    if '\\' in value or any(part in ('','.','..') for part in value.split('/')):
        _fail('unsafe relative asset path')
    return value


def parse_descriptor(content: bytes) -> PreparedDescriptor:
    if type(content) is not bytes:_fail('expected bytes')
    if len(content)>MAX_DESCRIPTOR_BYTES:_fail('descriptor exceeds 16 MiB')
    data=strict_json(content)
    _shape(data,('schema_version','kind','nonce','assets','prepared'))
    if data['schema_version']!='1.0' or data['kind']!='amsforge-prepared-mixed':_fail('unsupported schema or kind')
    _text(data['nonce'])
    if type(data['assets']) is not dict:_fail('assets must be an object')
    assets=[];roles=[]
    for path,raw in sorted(data['assets'].items()):
        safe_asset_path(path)
        _shape(raw,('sha256','size','role','logical_path','resolved_path'))
        if type(raw['sha256']) is not str or not _DIGEST.fullmatch(raw['sha256']):_fail('invalid SHA-256')
        if type(raw['size']) is not int or raw['size']<0:_fail('invalid asset size')
        if type(raw['role']) is not str or raw['role'] not in _ROLES:_fail('unknown asset role')
        role=raw['role'];roles.append(role)
        if role=='prepared':
            if raw['logical_path'] is not None or raw['resolved_path'] is not None:_fail('generated asset has source identity')
        elif role not in ('source','project') and raw['logical_path'] is None and raw['resolved_path'] is None:
            pass
        else:
            _text(raw['logical_path']);resolved=_text(raw['resolved_path'])
            if not resolved.startswith('/'):_fail('resolved input path must be absolute')
        assets.append((path,PreparedAsset(**raw)))
    if not roles.count('source') or any(roles.count(role)!=1 for role in ('project','bridges','deck')):
        _fail('missing or ambiguous captured inputs')
    if any(roles.count(role)>1 for role in ('policy','solver','probe-plan','recording-policy')):
        _fail('duplicate captured input role')
    if roles.count('probe-plan')!=roles.count('recording-policy'):_fail('probe plan and recording policy must be paired')
    refs=data['prepared'];_shape(refs,(field.name for field in fields(PreparedReferences)))
    if (refs['recording'] is not None)!=bool(roles.count('probe-plan')):
        _fail('prepared recording and captured recording inputs differ')
    inventory=dict(assets)
    for name,path in refs.items():
        if name=='recording' and path is None:continue
        safe_asset_path(path)
        if path not in inventory or inventory[path].role!='prepared':_fail('missing or wrongly typed prepared reference')
    return PreparedDescriptor(data['nonce'],tuple(assets),PreparedReferences(**refs))


def descriptor_bytes(descriptor: PreparedDescriptor) -> bytes:
    if not isinstance(descriptor,PreparedDescriptor):_fail('expected descriptor')
    data=asdict(descriptor)
    if len({path for path,_ in descriptor.assets})!=len(descriptor.assets):_fail('duplicate asset path')
    data['assets']={path:asdict(asset) for path,asset in descriptor.assets}
    content=canonical_json(data)
    parse_descriptor(content)
    return content


def require_capabilities(required: object, *, supported) -> tuple[str,...]:
    if type(required) is not list or any(type(name) is not str or not name for name in required):
        _fail('capabilities must be distinct names')
    if len(set(required))!=len(required):_fail('duplicate capability')
    missing=set(required)-set(supported)
    if missing:_fail('unsupported capability: '+', '.join(sorted(missing)))
    return tuple(required)


def encode_prepared_time(value: Fraction) -> list[str]:
    return encode_time(value)


def decode_prepared_time(raw: object) -> Fraction:
    return decode_time(raw)
