# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Explicit prepared records; no class names from inputs are dynamically loaded."""
from dataclasses import fields, is_dataclass, asdict
from fractions import Fraction
from pathlib import Path
from amsforge.frontend.source import SourceSpan
from amsforge.ir.codec import _span_from_data
from amsforge.runtime.rust_core.wire import encode_wire, decode_numeric
from amsforge.probes.codec import render_probe_artifact, read_probe_artifact
from amsforge.probes.model import ValidatedProbePlan
from .codec import strict_json, encode_prepared_time, decode_prepared_time, canonical_json

_TIMES={'tick_period_seconds','until_seconds','event_time_tolerance_seconds','max_step_seconds',
        'cdr_ui_seconds','source_stop_seconds'}


def pack(value):
    if isinstance(value,SourceSpan):return asdict(value)
    if isinstance(value,ValidatedProbePlan):return strict_json(render_probe_artifact(value).encode())
    if isinstance(value,Fraction):return encode_prepared_time(value)
    if isinstance(value,Path):return str(value)
    if is_dataclass(value):return {f.name:pack(getattr(value,f.name)) for f in fields(value)}
    if isinstance(value,(tuple,list)):return [pack(v) for v in value]
    if type(value) is dict:return {k:pack(v) for k,v in value.items()}
    if type(value) in (int,float):return strict_json(encode_wire(value))
    if value is None or type(value) in (str,bool):return value
    raise ValueError('unsupported prepared payload value')


def unpack(value,field=None):
    if field=='plan':return read_probe_artifact(canonical_json(value),artifact_kind='validated-plan')
    if field in _TIMES and value is not None:return decode_prepared_time(value)
    if field in ('start','step','stop') and type(value) is list:return decode_prepared_time(value)
    if field in ('requested_times','observation_times') and type(value) is list:
        return tuple(decode_prepared_time(v) for v in value)
    if type(value) is dict:
        if any(k.startswith('$') for k in value):return decode_numeric(value)
        if set(value)=={'path','start','end'}:return _span_from_data(value)
        return {k:unpack(v,k) for k,v in value.items()}
    if type(value) is list:return tuple(unpack(v) for v in value)
    if value is None or type(value) in (str,bool):return value
    raise ValueError('prepared numeric fields require canonical wire values')


def construct(cls,data):
    if type(data) is not dict or set(data)!={f.name for f in fields(cls)}:
        raise ValueError('unexpected prepared '+cls.__name__+' fields')
    return cls(**data)


def backend_from_data(raw):
    from amsforge.backends.ngspice.cosim_config import (NgspiceCosimConfig,NgspiceA2DConfig,
        NgspiceD2AChannel,NgspiceSampledRealChannel,NgspiceCrossConfig)
    from amsforge.backends.ngspice.solver_profile import NgspiceSolverPrecision
    data=unpack(raw)
    for key,cls in [('a2d',NgspiceA2DConfig),('d2a',NgspiceD2AChannel),
                    ('sampled_real',NgspiceSampledRealChannel),('cross',NgspiceCrossConfig)]:
        data[key]=tuple(construct(cls,v) for v in data[key])
    if data['solver_precision'] is not None:
        data['solver_precision']=construct(NgspiceSolverPrecision,data['solver_precision'])
    return construct(NgspiceCosimConfig,data)


def bridges_from_data(raw):
    from amsforge.bridges.model import BridgeConfiguration,BridgeSpec,BackendEndpoint,CrossEndpoint
    from amsforge.bridges.config import render_bridge_config,parse_bridge_config
    data=unpack(raw)
    data['bridges']=tuple(construct(BridgeSpec,v) for v in data['bridges'])
    for key in ('a2d_endpoints','d2a_endpoints','sampled_real_endpoints'):
        data[key]=tuple(construct(BackendEndpoint,v) for v in data[key])
    data['cross_endpoints']=tuple(construct(CrossEndpoint,v) for v in data['cross_endpoints'])
    config=construct(BridgeConfiguration,data)
    parse_bridge_config(render_bridge_config(config),'<prepared-bridges>')
    return config


def recording_from_data(raw):
    from amsforge.probes.recording.model import (PreparedRecording,RecordingPolicy,RequestedGrid,
        RecordedSignal,EventRecordingBinding,BridgeRecordingBinding)
    from amsforge.backends.ngspice.probe_recording import VoltageRecordingBinding
    from amsforge.probes.recording.policy import validate_policy
    data=unpack(raw)
    if data['policy']['requested_grid'] is not None:
        data['policy']['requested_grid']=construct(RequestedGrid,data['policy']['requested_grid'])
    data['policy']=construct(RecordingPolicy,data['policy']);validate_policy(data['policy'])
    for key,cls in [('signals',RecordedSignal),('event_bindings',EventRecordingBinding),
                    ('bridge_bindings',BridgeRecordingBinding),('analog_bindings',VoltageRecordingBinding)]:
        data[key]=tuple(construct(cls,v) for v in data[key])
    return construct(PreparedRecording,data)
