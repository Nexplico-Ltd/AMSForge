# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Native solver readings and auditable saved execution settings."""
import re
from .solver_profile import NgspiceSolverPrecision


def parse_solver_readback(content: bytes, requested: NgspiceSolverPrecision) -> dict[str, float]:
    observed = {}
    for line in content.decode('utf-8').splitlines():
        text = re.sub(r'^stdout\s+', '', line.strip())
        match = re.match(r'(?i)^(reltol|abstol|vntol)\s*(?:\((current|voltage)\)\s*)?=\s*(\S+)\s*$', text)
        if not match:
            if re.match(r'(?i)^(reltol|abstol|vntol)\b', text):
                raise ValueError('solver readback: ambiguous managed value')
            continue
        key = match[1].casefold()
        if match[2] is not None and match[2].casefold() != ('voltage' if key=='vntol' else 'current'):
            raise ValueError('solver readback: invalid native quantity label')
        if key in observed:
            raise ValueError(f'solver readback: duplicate {key}')
        try:
            observed[key] = float(match[3])
        except ValueError as exc:
            raise ValueError(f'solver readback: invalid {key}') from exc
    if observed != requested.options():
        raise ValueError('solver readback: missing or mismatched current native options')
    return observed


def build_solver_evidence(profile_bytes: bytes, runtime_deck: bytes, readback: bytes) -> tuple[dict, dict[str, bytes]]:
    from .solver_profile import parse_solver_profile
    import hashlib
    precision = parse_solver_profile(profile_bytes)
    if type(runtime_deck) is not bytes or not runtime_deck or type(readback) is not bytes:
        raise ValueError('solver evidence: missing runtime deck or native reading')
    observed = parse_solver_readback(readback, precision)
    artifacts = {'inputs/solver-profile.json': profile_bytes,
                 'ngspice-runtime.cir': runtime_deck, 'ngspice-solver-options.txt': readback}
    block = dict(schema_version='1.0', mode='explicit', requested_options=precision.options(),
                 observed_options=observed, readback_method='current-options-after-time-zero-v1',
                 artifacts={name: hashlib.sha256(content).hexdigest() for name, content in artifacts.items()})
    return block, artifacts


def validate_solver_evidence(block: object, *, artifacts: dict[str, bytes], original_deck: bytes,
                             max_step_seconds, save_none: bool, source_cross: bool = False) -> NgspiceSolverPrecision:
    import hashlib
    from .solver_profile import parse_solver_profile
    from .runtime_deck import prepare_runtime_deck
    fields={'schema_version','mode','requested_options','observed_options','artifacts','readback_method'}
    if type(block) is not dict or set(block)!=fields or block['schema_version']!='1.0' or block['mode']!='explicit' or block['readback_method']!='current-options-after-time-zero-v1':
        raise ValueError('solver evidence: invalid block fields/version/method')
    expected={'inputs/solver-profile.json','ngspice-runtime.cir','ngspice-solver-options.txt'}
    if type(block['artifacts']) is not dict or set(block['artifacts'])!=expected:
        raise ValueError('solver evidence: incomplete artifact inventory')
    for name in expected:
        if name not in artifacts or hashlib.sha256(artifacts[name]).hexdigest()!=block['artifacts'][name]:
            raise ValueError(f'solver evidence: artifact hash mismatch: {name}')
    precision=parse_solver_profile(artifacts['inputs/solver-profile.json'])
    for field in ('requested_options','observed_options'):
        options=block[field]
        if type(options) is not dict or set(options)!=set(precision.options()) or any(type(v) not in (int,float) for v in options.values()) or options!=precision.options():
            raise ValueError(f'solver evidence: {field} mismatch')
    parse_solver_readback(artifacts['ngspice-solver-options.txt'], precision)
    generated=prepare_runtime_deck(original_deck,max_step_seconds=max_step_seconds,save_none=save_none,precision=precision,source_cross=source_cross)
    if generated!=artifacts['ngspice-runtime.cir']:
        raise ValueError('solver evidence: captured runtime deck mismatch')
    return precision
