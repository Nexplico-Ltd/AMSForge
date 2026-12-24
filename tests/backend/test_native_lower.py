# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Conservative native refusal preserves validated source provenance."""
from dataclasses import replace
import json

import pytest

from amsforge.backends.ngspice.native_lower import (
    NativeLoweringError, check_native_eligibility, lower_native,
)
from amsforge.bridges.config import parse_bridge_config
from amsforge.ir import render_ir_json
from tests.backend.test_native_capability import installed, evidence
from tests.bridges.test_config import configuration
from tests.ir.test_mixed_ir import SOURCE, build

DECK = b'''AMSForge native eligibility fixture
pre_osdi model.osdi
.model af_instance af_model
N1 out af_instance
Vdrive drive 0 dc 0 external
Rdrive drive out 1k
C1 out 0 1u
.tran 10u 4m
.end
'''


def config():
    return parse_bridge_config(json.dumps(configuration()), 'bridges.json')


def test_unsupported_delay_retains_source_span(installed):
    module = build(SOURCE.replace('reacted = 1', '#1 reacted = 1'))
    result = check_native_eligibility(module, config(), DECK, evidence(installed))
    diagnostic = next(d for d in result.diagnostics if d.code == 'NATIVE_EVENT_UNSUPPORTED')
    assert diagnostic.span.path == 'model.vams'
    assert diagnostic.span.start.line == 8
    assert not result.eligible


def test_unqualified_mapping_rejected(installed):
    with pytest.raises(NativeLoweringError) as caught:
        lower_native(build(), config(), DECK, evidence(installed))
    assert any(d.code == 'NATIVE_MAPPING_UNQUALIFIED' for d in caught.value.diagnostics)
    assert any(d.config_path == 'bridges.json' and d.pointer for d in caught.value.diagnostics)


def test_case_alias_binding_rejected(installed):
    bad = DECK.replace(b'Rdrive', b'vDRIVE other 0 dc 0 external\nRdrive')
    result = check_native_eligibility(build(), config(), bad, evidence(installed))
    assert any(d.code == 'NATIVE_DECK_BINDING' for d in result.diagnostics)


def test_reversed_source_polarity_preserved_or_rejected(installed):
    bad = DECK.replace(b'Vdrive drive 0', b'Vdrive 0 drive')
    result = check_native_eligibility(build(), config(), bad, evidence(installed))
    assert not result.eligible
    assert bad == DECK.replace(b'Vdrive drive 0', b'Vdrive 0 drive')


def test_native_refusal_is_deterministic_and_preserves_origin_ids(installed, tmp_path):
    from tests.ir.test_project_ir import build as project_build
    data = configuration()
    data['module'] = 'top'
    bridge = parse_bridge_config(json.dumps(data), 'bridges.json')
    source = SOURCE.replace('module feedback', 'module top')
    module = project_build(tmp_path, source, bridge)
    bridge = replace(bridge, bridges=module.bridges)
    original = render_ir_json(module)
    first = check_native_eligibility(module, bridge, DECK, evidence(installed))
    second = check_native_eligibility(module, bridge, DECK, evidence(installed))
    assert first == second and not first.eligible
    assert module.event_processes[0].origin_id is not None
    assert render_ir_json(module) == original
    assert any(d.span == module.event_processes[0].span for d in first.diagnostics)


def test_independent_ir_validation_runs_before_native_refusal(installed):
    module = build()
    forged = replace(module, bridges=(replace(module.bridges[0], symbol='missing'), *module.bridges[1:]))
    from amsforge.ir import IRValidationError
    with pytest.raises(IRValidationError):
        check_native_eligibility(forged, config(), DECK, evidence(installed))
