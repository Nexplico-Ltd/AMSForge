# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Differential native CDR artifact rendering and independent corruption refusal."""
import json
import os
from pathlib import Path
import subprocess

import pytest
from tests.backend.test_native_cosim_abi import pinned_native_environment
from tests.benchmarks.test_cdr_observations import observations, render


@pytest.mark.parametrize('damage', [None, 'endpoint', 'duplicate_clock', 'nan', 'origin', 'source-path'])
def test_native_cdr_rendering(pinned_native_environment, observations, damage):
    root, origins = observations
    expected = render(observations)
    from amsforge.ir import parse_ir_json
    from amsforge.ir.partition import partition_mixed_ir
    from amsforge.runtime.physical_time import CosimConfig
    from amsforge.runtime.rust_core.physical_lower import lower_physical
    from fractions import Fraction
    module = parse_ir_json((root / 'model.ir.json').read_text())
    parts = partition_mixed_ir(module)
    program = lower_physical(parts.event, CosimConfig(Fraction(1,10**12), Fraction(4096,10**9)),
                             tuple(b.target for b in parts.a2d + parts.sampled_real))
    (root / 'native-cdr-program.json').write_bytes(program.payload)
    if damage == 'source-path':
        module = json.loads((root / 'model.ir.json').read_bytes())
        for row in module['origins']:
            row['declaration_span']['path'] = None
        origins['origins'] = module['origins']
        (root / 'model.ir.json').write_text(json.dumps(module))
    elif damage == 'origin':
        origins['origins'] = []
    elif damage == 'duplicate_clock':
        p = root / 'assignments.ndjson'
        lines = p.read_text().splitlines()
        lines.insert(2, lines[1])
        p.write_text('\n'.join(lines) + '\n')
    elif damage:
        p = root / 'cdr-grid-raw.ndjson'
        lines = p.read_text().splitlines()
        if damage == 'endpoint':
            lines.pop()
        else:
            lines[1] = '{"time":{"numerator":1,"denominator":1000000000},"voltage":NaN}'
        p.write_text('\n'.join(lines) + '\n')
    (root / 'origin-map.json').write_text(json.dumps(origins))
    project = Path(__file__).resolve().parents[2]
    execution = subprocess.run(['cargo', 'test', '--manifest-path', str(project / 'native/cosim-worker/Cargo.toml'),
                                '--locked', '--offline', '--test', 'cdr', '--', '--ignored'],
                               env=dict(os.environ, AMSFORGE_NATIVE_CDR_FIXTURE=str(root)),
                               capture_output=True, text=True, timeout=120)
    assert "running 1 test" in execution.stdout, execution.stdout + execution.stderr
    if damage:
        assert execution.returncode != 0
        assert not (root / 'cdr-events.ndjson').exists()
        assert not (root / 'cdr-vctrl.ndjson').exists()
    else:
        assert execution.returncode == 0, execution.stdout + execution.stderr
        for name, content in expected.items():
            assert (root / name).read_bytes() == content
