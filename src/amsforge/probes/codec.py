# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Strict versioned JSON artifacts, with typed immutable reconstruction."""
from dataclasses import fields,is_dataclass
import json
import math
import re
import types
from typing import get_args,get_origin,get_type_hints,Union
from amsforge.frontend.source import SourcePosition,SourceSpan
from . import model,selectors
from .fingerprints import plan_fingerprint

_KINDS={'inventory':model.SignalInventory,'validated-plan':model.ValidatedProbePlan,
        'pending-plan':model.PendingProbePlan,'approval-record':model.ApprovalRecord,
        'result':model.ValidationResult}
_TYPES={cls.__name__:cls for cls in (SourcePosition,SourceSpan,*_KINDS.values(),
    model.SignalEntry,model.PortRef,model.ProbeRequest,model.ResolvedProbe,model.SelectionSource,
    model.BackendBinding,model.CapabilityResult,model.ProbeDiagnostic,model.ChangeClassification,
    selectors.HierarchicalSelector,selectors.Identifier,selectors.EscapedIdentifier,
    selectors.WildcardSingle,selectors.WildcardRecursive)}


class ProbeArtifactError(ValueError):
    pass


def _encode(value):
    if is_dataclass(value):
        return {'_type':type(value).__name__,**{f.name:_encode(getattr(value,f.name)) for f in fields(value)}}
    if isinstance(value,tuple):return [_encode(v) for v in value]
    if value is None or type(value) in (str,bool,int):return value
    if type(value) is float and math.isfinite(value):return value
    raise ProbeArtifactError('unsupported artifact value')


def render_probe_artifact(artifact: object) -> str:
    if type(artifact) not in _KINDS.values():raise ProbeArtifactError('unsupported probe artifact')
    return json.dumps(_encode(artifact),sort_keys=True,indent=2,ensure_ascii=False,allow_nan=False)+'\n'


def _untyped(value,depth):
    if depth>128:raise ProbeArtifactError('artifact nesting limit')
    if type(value) is list:return tuple(_untyped(v,depth+1) for v in value)
    if value is None or type(value) in (str,bool,int,float):return value
    raise ProbeArtifactError('untyped semantic values must be scalars or tuples')


def _decode(expected,value,depth=0,forward=False):
    if depth>128:raise ProbeArtifactError('artifact nesting limit')
    origin=get_origin(expected);args=get_args(expected)
    if origin in (Union,types.UnionType):
        for alternative in args:
            try:return _decode(alternative,value,depth+1,forward)
            except (ProbeArtifactError,ValueError,TypeError):pass
        raise ProbeArtifactError('artifact union field has wrong type')
    if expected is tuple or origin is tuple:
        if type(value) is not list:raise ProbeArtifactError('expected array')
        if not args:return tuple(_untyped(v,depth+1) for v in value)
        if len(args)==2 and args[1] is Ellipsis:
            return tuple(_decode(args[0],v,depth+1,forward) for v in value)
        if len(args)!=len(value):raise ProbeArtifactError('tuple field has wrong length')
        return tuple(_decode(t,v,depth+1,forward) for t,v in zip(args,value))
    if isinstance(expected,type) and is_dataclass(expected):
        if type(value) is not dict or value.get('_type')!=expected.__name__:
            raise ProbeArtifactError('record type mismatch')
        names={f.name for f in fields(expected)}
        if not names<=value.keys() or not forward and set(value)!=names|{'_type'}:
            raise ProbeArtifactError('missing or unknown artifact fields')
        hints=get_type_hints(expected)
        record=expected(**{name:_decode(hints[name],value[name],depth+1,forward) for name in names})
        _check(record)
        return record
    if expected is type(None) and value is None:return None
    if expected in (str,bool,int,float) and type(value) is expected:return value
    raise ProbeArtifactError('artifact field has wrong type')


def _digest(value):
    return isinstance(value,str) and re.fullmatch('[0-9a-f]{64}',value) is not None


def _check(record):
    if hasattr(record,'schema_version'):
        version=record.schema_version
        if isinstance(record,model.SignalInventory):
            if not re.fullmatch(r'1\.[0-9]+',version):raise ProbeArtifactError('unsupported inventory version')
        elif version!='1.0':raise ProbeArtifactError('unsupported artifact version')
    if isinstance(record,SourcePosition):
        if record.offset<0 or record.line<1 or record.column<1:raise ProbeArtifactError('invalid source position')
    if isinstance(record,SourceSpan) and record.end.offset<record.start.offset:
        raise ProbeArtifactError('invalid source span')
    if isinstance(record,model.SignalEntry):
        if not record.id.startswith('sig_') or not _digest(record.id[4:]):raise ProbeArtifactError('invalid signal ID')
        if record.kind not in ('electrical_node','event_variable','bridge_signal') or not record.canonical_path:
            raise ProbeArtifactError('invalid signal entity')
    if isinstance(record,model.SignalInventory):
        ids=[s.id for s in record.signals]
        paths=[p for s in record.signals for p in (s.canonical_path,*s.aliases)]
        if len(set(ids))!=len(ids) or len(set(paths))!=len(paths):raise ProbeArtifactError('duplicate inventory identities')
    if isinstance(record,model.ValidatedProbePlan):
        if not record.requests or not record.probes:raise ProbeArtifactError('empty validated plan')
        for value in (record.fingerprint,record.elaboration_fingerprint,record.backend_fingerprint,record.registry_fingerprint):
            if not _digest(value):raise ProbeArtifactError('invalid plan fingerprint')
        if record.fingerprint!=plan_fingerprint(record):raise ProbeArtifactError('plan fingerprint mismatch')
        keys={(p.signal_id,p.operation) for p in record.probes}
        if len(keys)!=len(record.probes):raise ProbeArtifactError('duplicate probes')
        if any((b.signal_id,b.operation) not in keys for b in record.bindings) or any((c.signal_id,c.operation) not in keys or not c.observable for c in record.capabilities):
            raise ProbeArtifactError('dangling or unsupported plan capability')
    if isinstance(record,model.ValidationResult):
        if record.status=='valid':
            okay=record.probe_plan is not None and record.pending_plan is None and not any(d.severity=='error' for d in record.diagnostics)
        elif record.status=='invalid':okay=record.probe_plan is None and record.pending_plan is None and bool(record.diagnostics)
        elif record.status=='approval_required':okay=record.probe_plan is None and record.pending_plan is not None
        else:okay=False
        if not okay:raise ProbeArtifactError('contradictory validation status')
    if isinstance(record,model.PendingProbePlan):
        from .approval import verify_pending
        verify_pending(record)
    if isinstance(record,model.ApprovalRecord):
        from .approval import verify_record
        verify_record(record)


def read_probe_artifact(content: bytes, *, artifact_kind: str) -> object:
    def pairs(items):
        result={}
        for key,value in items:
            if key in result:raise ProbeArtifactError('duplicate JSON key')
            result[key]=value
        return result
    try:
        if artifact_kind not in _KINDS:raise ProbeArtifactError('unknown artifact kind')
        data=json.loads(content.decode('utf-8'),object_pairs_hook=pairs,
                        parse_constant=lambda v: (_ for _ in ()).throw(ProbeArtifactError('nonfinite JSON')))
        # JSON exponent overflow is finite-checked independently of parse_constant.
        def finite(value):
            if isinstance(value,float) and not math.isfinite(value):raise ProbeArtifactError('nonfinite JSON')
            if isinstance(value,(dict,list)):
                for child in (value.values() if isinstance(value,dict) else value):finite(child)
        finite(data)
        return _decode(_KINDS[artifact_kind],data,forward=artifact_kind=='inventory')
    except (UnicodeError,json.JSONDecodeError,ValueError,TypeError,RecursionError) as exc:
        raise ProbeArtifactError(str(exc)) from exc
