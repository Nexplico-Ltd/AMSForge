# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Original-byte evidence for saved CDR execution, independent of live paths."""
import hashlib
import json
from pathlib import Path

from amsforge.project import ProjectInput


def capture_cdr_inputs(input: ProjectInput, *, bridge_bytes: bytes,
                       deck_bytes: bytes, policy_bytes: bytes | None,
                       solver_profile_bytes: bytes | None = None) -> dict[str, bytes]:
    if not input.manifest_content or hashlib.sha256(input.manifest_content).hexdigest() != input.manifest_sha256:
        raise ValueError('CDR project manifest bytes are missing or inconsistent')
    project = json.loads(input.manifest_content)
    names = project.get('sources', [])
    expected = {f'source/{name}.vams' for name in
                ('cdr_top', 'prbs', 'alexander_pd', 'charge_pump', 'loop_filter', 'vco')}
    if project.get('top') != 'cdr_top' or set(names) != expected or len(names) != 6:
        raise ValueError('CDR project requires exactly the six frozen logical sources')
    sources = {source.path.relative_to(input.manifest_path.parent).as_posix(): source
               for source in input.sources}
    if set(sources) != expected:
        raise ValueError('CDR project source identities are inconsistent')
    artifacts = {'inputs/project.json': input.manifest_content,
                 'inputs/bridges.json': bridge_bytes, 'inputs/testbench.cir': deck_bytes}
    for name in sorted(sources):
        source = sources[name]
        if hashlib.sha256(source.content).hexdigest() != source.sha256:
            raise ValueError(f'CDR project captured source hash mismatch: {name}')
        artifacts['inputs/'+name] = source.content
    if solver_profile_bytes is not None:
        artifacts['inputs/solver-profile.json'] = solver_profile_bytes
    if policy_bytes is not None:
        artifacts['inputs/policy.json'] = policy_bytes
    if any(type(value) is not bytes for value in artifacts.values()):
        raise ValueError('CDR project input evidence must contain captured bytes')
    return artifacts
