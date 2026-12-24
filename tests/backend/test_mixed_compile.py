# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import json
from tests.ir.test_mixed_ir import build
from tests.bridges.test_config import configuration
from amsforge.bridges.config import parse_bridge_config


def test_mixed_analog_lowering():
    from amsforge.backends.ngspice.mixed_compile import render_mixed_backend
    artifacts = render_mixed_backend(build(), parse_bridge_config(json.dumps(configuration()), 'bridges.json'))
    assert set(artifacts) == {'model.ir.json', 'model.va', 'model.cir', 'bridges.json'}
    assert 'I(' in artifacts['model.va']
    assert 'reacted' not in artifacts['model.va']
    assert json.loads(artifacts['model.ir.json'])['schema_version'] == '1.8'
