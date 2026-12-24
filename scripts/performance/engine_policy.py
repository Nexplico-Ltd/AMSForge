# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Explicit repository benchmark policy; mixed scenarios remain Python controls."""
import importlib.metadata
import json
from amsforge.performance.codec import require
from amsforge.runtime.rust_core.provenance import validate_engine_block,runtime_identity


def scenario_engine(requested:str,family:str)->str:
    require(requested in ('python','rust') and family in ('event','mixed'),'event engine policy')
    return requested if family=='event' else 'python'


def installed_runtime_identity():
    try:importlib.metadata.version('amsforge-rust-runtime')
    except importlib.metadata.PackageNotFoundError:return None
    from amsforge.runtime.rust_core.loader import load_runtime
    runtime=load_runtime()
    raw=getattr(runtime,'BUILD_IDENTITY',None)
    build=json.loads(raw) if raw is not None else None
    return dict(identity=runtime_identity(),build=build)


def validate_actual_engine(manifest:dict,resolved:str,runtime:dict|None)->str:
    require(resolved in ('python','rust'),'resolved engine')
    require(type(manifest) is dict,'engine manifest must be an object')
    if resolved=='python':
        require('event_engine' not in manifest,'Python request contains unexpected engine evidence')
        return 'python'
    require(type(runtime) is dict and type(runtime.get('identity')) is dict,'installed Rust engine identity required')
    require('event_engine' in manifest,'requested Rust engine evidence missing')
    require(validate_engine_block(manifest['event_engine'])==runtime['identity'],'Rust engine binary identity mismatch')
    return 'rust'
