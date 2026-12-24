# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Persistent accepted-point source monitors and physical endpoint proof."""
from fractions import Fraction
import math
from amsforge.runtime.cosim_contracts import CosimError
from amsforge.runtime.cross_events import CrossSignState, CrossNotification
from .cosim_config import NgspiceCrossConfig


class SourceCrossMonitorSet:
    """Share native endpoints while retaining per-source direction histories."""
    def __init__(self, configs: tuple[NgspiceCrossConfig,...]):
        if type(configs) is not tuple or any(not isinstance(c,NgspiceCrossConfig) for c in configs):
            raise CosimError('source cross configuration must be immutable')
        if len({c.monitor_id for c in configs})!=len(configs):raise CosimError('duplicate source cross identity')
        self.configs=configs
        self.native_inventory=tuple(dict.fromkeys((c.node.casefold(),c.threshold) for c in configs))
        if len(self.native_inventory)>64:raise CosimError('native source crossing supports at most 64 endpoints')
        self.states={c.monitor_id:CrossSignState(c.direction) for c in configs}
        self._initialized=False
        self._last=None

    def _values(self, voltages):
        if type(voltages) is not dict:raise CosimError('invalid source voltage batch')
        values=[]
        for c in self.configs:
            v=voltages.get(c.node.casefold())
            if type(v) not in (int,float) or not math.isfinite(v):
                raise CosimError('missing or nonfinite source cross voltage',span=c.span)
            diff=v-c.threshold
            if not math.isfinite(diff):raise CosimError('nonfinite source cross difference',span=c.span)
            values.append(diff)
        return tuple(values)

    def initialize(self, voltages: dict[str,float]) -> None:
        if self._initialized:raise CosimError('source cross baseline already initialized')
        values=self._values(voltages)
        for c,v in zip(self.configs,values):self.states[c.monitor_id].initialize(v)
        self._initialized=True

    def accept(self,time: Fraction,voltages: dict[str,float],*,observation_id: int) -> tuple[CrossNotification,...]:
        if not self._initialized:raise CosimError('source cross baseline missing')
        if not isinstance(time,Fraction) or time<=0 or type(observation_id) is not int or observation_id<=0:
            raise CosimError('invalid accepted source observation identity')
        values=self._values(voltages)
        record=(time,observation_id,values)
        if self._last is not None:
            if record==self._last:return ()
            if time<=self._last[0] or observation_id<=self._last[1]:
                raise CosimError('stale or changed accepted source observation',time=time)
        self._last=record
        result=[]
        for c,v in zip(self.configs,values):
            direction=self.states[c.monitor_id].accept(v)
            if direction is not None:result.append(CrossNotification(c.monitor_id,direction,observation_id))
        return tuple(result)


def resolve_source_cross(module, config) -> tuple[NgspiceCrossConfig,...]:
    """Require actual ground-referenced voltage contributions for every source."""
    from amsforge.ir.validate import validate_ir
    from amsforge.ir.extended_validate import walk_nodes
    from amsforge.ir.model import IRContribution
    validate_ir(module)
    origins={o.id:o for o in module.origins}
    aliases={}
    for d in module.declarations:
        o=origins.get(d.origin_id)
        if o is not None:aliases['.'.join((*o.instance_path,o.original_symbol))]=d.name
    for c in module.cross_events:
        aliases.update({alias:c.node.symbol for alias in c.source_aliases})
    driven=set()
    for n in walk_nodes(module.analog_processes):
        if isinstance(n,IRContribution) and n.target.kind=='probe_v' and len(n.target.operands)==1:
            driven.add(n.target.operands[0].symbol)
    if config.d2a_endpoints:
        _refuse_algebraic_feedthrough(module,driven)
    endpoints={aliases.get(e.target):e for e in config.cross_endpoints}
    required={c.node.symbol for c in module.cross_events}
    if None in endpoints or set(endpoints)!=required:raise CosimError('source cross endpoint inventory mismatch')
    result=[]
    for c in module.cross_events:
        if c.node.symbol not in driven:raise CosimError('source cross requires proven model_output voltage contribution',span=c.span)
        e=endpoints[c.node.symbol]
        result.append(NgspiceCrossConfig(c.id,e.node,c.threshold.literal_value,c.direction,c.body_id,c.span))
    SourceCrossMonitorSet(tuple(result))
    return tuple(result)


def _refuse_algebraic_feedthrough(module,driven):
    """Prove held model outputs do not change algebraically after D2A updates."""
    from amsforge.ir.model import IRAnalogAssignment,IRContribution,IRIf
    from amsforge.frontend.semantic import Domain
    graph={}
    opaque={'@derivative','@current'}
    inputs={d.name for d in module.declarations if d.domain is Domain.ANALOG and d.kind in ('port','electrical') and d.name not in driven}
    def dependencies(expr):
        if expr.kind=='idtmod':return set()
        result={expr.symbol} if expr.kind=='reference' else set()
        if expr.kind=='ddt':result.add('@derivative')
        if expr.kind=='probe_i':result.add('@current')
        for child in expr.operands:result.update(dependencies(child))
        return result
    def statements(rows,controls=frozenset()):
        for row in rows:
            if isinstance(row,IRIf):
                nested=controls|dependencies(row.condition)
                statements(row.then_statements,nested);statements(row.else_statements,nested)
            elif isinstance(row,IRAnalogAssignment):
                graph.setdefault(row.target.symbol,set()).update(controls|dependencies(row.value))
            elif isinstance(row,IRContribution) and row.target.kind=='probe_v' and len(row.target.operands)==1:
                graph.setdefault(row.target.operands[0].symbol,set()).update(controls|dependencies(row.value))
    for process in module.analog_processes:statements(process.statements)
    for monitor in module.cross_events:
        pending=[monitor.node.symbol];seen=set()
        while pending:
            symbol=pending.pop()
            if symbol in seen:continue
            seen.add(symbol)
            if symbol in inputs|opaque:
                raise CosimError('source cross model output has unproven algebraic D2A feedthrough',span=monitor.span)
            pending.extend(graph.get(symbol,()))


def verify_source_cross_capability(library_path):
    """Require the separately qualified pinned binary, never export-only trust."""
    import hashlib,json
    from pathlib import Path
    from .storage import _unique_object
    from .shared import NgspiceLibraryError
    try:
        library=Path(library_path).resolve(strict=True)
        raw=Path(str(library)+'.source-cross.json').read_bytes()
        block=json.loads(raw,object_pairs_hook=_unique_object)
        digest=hashlib.sha256(library.read_bytes()).hexdigest()
        return _validate_capability({**block,'manifest_sha256':hashlib.sha256(raw).hexdigest()},digest)
    except (OSError,ValueError,TypeError,UnicodeError) as exc:
        raise NgspiceLibraryError(f'cannot verify ngspice source crossing capability: {exc}') from exc


from .crossing import _IDENTITY
_SOURCE_IDENTITY={**_IDENTITY,'capability':'source-cross-events-v1',
              'source_cross_patch_sha256':'44897fcf5f00c1b0f0679aa2f824c488239d364e3aff715e0c995f69b1180187',
              'lifecycle':'persistent-accepted-strict-side-v1'}

_QUALIFICATION_SHA256='0dc3f76cc3872715fc77189fb6465e3113c5110669afad8d806c1b2928b120be'

def _validate_capability(block,library_sha256):
    import copy,re
    from .crossing import _IDENTITY
    from .shared import NgspiceLibraryError
    expected=_SOURCE_IDENTITY
    try:
        if type(block) is not dict or set(block)!={*expected,'library_sha256','manifest_sha256','physical_probes'}:
            raise ValueError('invalid source cross capability fields')
        if type(block['schema_version']) is not int:raise ValueError('invalid source cross schema')
        for k,v in expected.items():
            if block[k]!=v:raise ValueError(f'unsupported source cross {k}')
        for k in ('library_sha256','manifest_sha256'):
            if type(block[k]) is not str or re.fullmatch('[0-9a-f]{64}',block[k]) is None:raise ValueError('invalid source cross digest')
        if block['library_sha256']!=library_sha256:raise ValueError('source cross binary mismatch')
        probes=block['physical_probes']
        if type(probes) is not dict or set(probes)!={'smooth','zero_plateau','capacity','qualification_sha256'}:raise ValueError('missing source cross physical qualification')
        for k in probes:
            if type(probes[k]) is not str or re.fullmatch('[0-9a-f]{64}',probes[k]) is None:raise ValueError('invalid source cross physical signature')
        if probes['qualification_sha256']!=_QUALIFICATION_SHA256:raise ValueError('unrecognized physical qualification route')
        return copy.deepcopy(block)
    except (ValueError,TypeError,KeyError) as exc:
        raise NgspiceLibraryError(f'cannot verify ngspice source crossing capability: {exc}') from exc


def validate_source_cross_evidence(block,*,library_sha256,inventory):
    import copy
    from .shared import NgspiceLibraryError
    from .crossing import CROSSING_RESOLUTION
    from amsforge.runtime.physical_time import time_record
    if type(block) is not dict or set(block)!={'schema_version','inventory','capability','resolution_seconds','baseline','notifications'}:
        raise NgspiceLibraryError('invalid source cross evidence fields')
    import json
    def canonical(value):
        try:return json.dumps(value,sort_keys=True,allow_nan=False,separators=(',',':'))
        except (ValueError,TypeError) as exc:raise NgspiceLibraryError('invalid source cross evidence value') from exc
    if block['schema_version']!='1.0' or type(block['inventory']) is not list or not block['inventory'] or canonical(block['inventory'])!=canonical(inventory) or canonical(block['resolution_seconds'])!=canonical(time_record(CROSSING_RESOLUTION)):
        raise NgspiceLibraryError('source cross evidence inventory or resolution mismatch')
    _validate_capability(block['capability'],library_sha256)
    import re
    for role,name in [('baseline','source-cross-baseline.json'),('notifications','source-cross-notifications.ndjson')]:
        ref=block[role]
        if type(ref) is not dict or set(ref)!={'file','sha256'} or ref['file']!=name or type(ref['sha256']) is not str or re.fullmatch('[0-9a-f]{64}',ref['sha256']) is None:
            raise NgspiceLibraryError('invalid source cross trace identity')
    return copy.deepcopy(block)


def source_cross_evidence(module,configs,capability):
    """Bind backend inventory to specialized source descriptors and origins."""
    capability=_validate_capability(capability,capability.get('library_sha256') if type(capability) is dict else None)
    rows=[]
    by_id={c.monitor_id:c for c in configs}
    if set(by_id)!={c.id for c in module.cross_events}:raise CosimError('source cross evidence inventory mismatch')
    for c in module.cross_events:
        setting=by_id[c.id]
        if (setting.body_id,setting.direction,setting.threshold,setting.span)!=(c.body_id,c.direction,c.threshold.literal_value,c.span):
            raise CosimError('source cross evidence differs from source',span=c.span)
        rows.append(dict(monitor_id=c.id,body_id=c.body_id,source_origin=c.origin_id,
                         source_span=c.span.to_dict(),source_symbol=c.node.symbol,
                         source_aliases=list(c.source_aliases),node=setting.node,
                         threshold=setting.threshold,direction=c.direction))
    from amsforge.runtime.physical_time import time_record
    return dict(schema_version='1.0',inventory=rows,capability=capability,
                resolution_seconds=time_record(Fraction(1,10**16)))


def resolve_bound_source_cross(module,config,deck_bytes):
    """Check the configured concrete node against its exact N1 source port."""
    from amsforge.ir.partition import partition_mixed_ir
    rows=resolve_source_cross(module,config)
    ports=partition_mixed_ir(module).analog.ports
    instances=[line.split()[1:-1] for line in deck_bytes.decode().splitlines()
               if line.split() and line.split()[0].casefold()=='n1' and line.split()[-1].casefold()=='af_instance']
    if len(instances)!=1 or len(instances[0])!=len(ports):raise CosimError('source cross requires one correctly bound N1 instance')
    mapping=dict(zip(ports,instances[0]))
    for c,row in zip(module.cross_events,rows):
        if mapping.get(c.node.symbol,'').casefold()!=row.node.casefold():raise CosimError('source cross concrete node differs from monitored model port',span=c.span)
    return rows
