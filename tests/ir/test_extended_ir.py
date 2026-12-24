# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from dataclasses import replace
import json
from pathlib import Path

import pytest

from amsforge.bridges.config import parse_bridge_config
from amsforge.ir import parse_ir_json, render_ir_json, validate_ir, IRValidationError
from amsforge.ir.partition import partition_mixed_ir
from tests.ir.test_project_ir import build

SOURCE = """module cap(p); inout p; electrical p; parameter real c=1e-12;
analog begin I(p)<+-c*ddt(V(p)); end endmodule
module events; integer drive; initial begin drive=0; #1 drive=1; end endmodule
module top(p); inout p; electrical p; cap a(.p(p)); events e(); endmodule"""


def configuration():
    fixture = Path(__file__).parents[1] / 'integration/fixtures/mixed_rc_feedback.bridges.json'
    data = json.loads(fixture.read_text())
    data['module'] = 'top'
    data['bridges']['a2d'] = []
    data['backends']['ngspice']['a2d'] = []
    data['bridges']['d2a'][0]['source'] = 'top.e.drive'
    return parse_bridge_config(json.dumps(data), 'project.bridges.json')


def test_extended_ir_round_trip_and_projections(tmp_path):
    ir = build(tmp_path, SOURCE, configuration())
    text = render_ir_json(ir)
    assert render_ir_json(parse_ir_json(text)) == text
    data = json.loads(text)
    assert data['schema_version'] == '1.10'
    assert 'origins' in data
    assert 'triggers' in data['event_processes'][0]
    assert 'trigger' not in data['event_processes'][0]
    assert data['declarations'][0]['port_direction'] == 'inout'
    parts = partition_mixed_ir(ir)
    assert parts.analog.schema_version == '1.9'
    assert parts.event.schema_version == '1.10'
    assert parts.event.analog_processes == ()
    assert all(d.domain.value == 'none' for d in parts.event.declarations)
    assert parts.analog.analog_processes[0].statements[0].value.operands[0].operator == '-'
    assert parts.d2a[0].source == ir.bridges[0].symbol
    validate_ir(parts.analog)
    validate_ir(parts.event)


@pytest.mark.parametrize('version', ['1.0','1.1','1.2','1.3','1.4','1.5','1.6','1.7','1.8','1.9'])
def test_old_schema_rejects_extended_payloads(tmp_path, version):
    ir = build(tmp_path, SOURCE, configuration())
    data = json.loads(render_ir_json(ir))
    data['schema_version'] = version
    with pytest.raises(IRValidationError):
        parse_ir_json(json.dumps(data))
    with pytest.raises(IRValidationError):
        validate_ir(replace(ir, schema_version=version))


@pytest.mark.parametrize('mutation', ['origin','unknown_field','driver','derivative'])
def test_forged_extended_ir_fails_independent_validation(tmp_path, mutation):
    data = json.loads(render_ir_json(build(tmp_path, SOURCE, configuration())))
    if mutation == 'origin':
        data['declarations'][0]['origin_id'] = 'missing'
    elif mutation == 'unknown_field':
        data['declarations'][0]['unexpected'] = 1
    elif mutation == 'driver':
        data['bridges'][0]['symbol'] = data['declarations'][0]['name']
    else:
        data['analog_processes'][0]['statements'][0]['target']['kind'] = 'ddt'
    with pytest.raises(IRValidationError):
        parse_ir_json(json.dumps(data))


def test_old_in_memory_ir_cannot_hide_origin_or_trigger_metadata(tmp_path):
    from amsforge.ir.extended_validate import domain_views
    ir = build(tmp_path, SOURCE, configuration())
    analog, event = domain_views(ir)
    origin_declaration = replace(analog.declarations[0], origin_id='forged')
    with pytest.raises(IRValidationError):
        validate_ir(replace(analog, declarations=(origin_declaration, *analog.declarations[1:])))


def test_bridge_ids_cannot_collide_with_ir_node_ids(tmp_path):
    ir = build(tmp_path, SOURCE, configuration())
    with pytest.raises(IRValidationError):
        validate_ir(replace(ir, bridges=(replace(ir.bridges[0], id=ir.declarations[0].id),)))
