# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import json
from dataclasses import replace
import pytest
from amsforge.frontend.analyzer import analyze_text
from amsforge.frontend.semantic import Domain
from amsforge.ir import render_ir_json, parse_ir_json
from amsforge.ir.build import IRBuildError
from amsforge.ir.validate import IRValidationError, validate_ir
from tests.bridges.test_config import configuration

SOURCE = '''module feedback(out);
output out;
electrical out;
parameter real conductance = 0.001;
integer sense;
integer reacted;
analog begin I(out) <+ conductance * V(out); end
always @(posedge sense) reacted = 1;
endmodule'''


def build(source=SOURCE, data=None):
    from amsforge.bridges.config import parse_bridge_config
    from amsforge.ir.build_mixed import build_mixed_ir
    return build_mixed_ir(analyze_text(source, 'model.vams', mixed=True),
                          parse_bridge_config(json.dumps(data or configuration()), 'bridges.json'))


def test_mixed_schema_18_round_trip():
    module = build()
    assert module.schema_version == '1.8'
    assert len(module.analog_processes) == len(module.event_processes) == 1
    assert module.bridges[0].config_path == 'bridges.json'
    rendered = render_ir_json(module)
    assert render_ir_json(parse_ir_json(rendered)) == rendered
    assert 'Vdrive' not in rendered
    assert module.event_processes[0].span.path == 'model.vams'


@pytest.mark.parametrize('source', [
    SOURCE.replace('integer sense;', 'integer sense; initial sense = 0;'),
    SOURCE.replace('conductance * V(out)', 'reacted * V(out)'),
    SOURCE.replace('reacted = 1', 'reacted = V(out)'),
    SOURCE.replace('integer sense;', 'real sense;'),
])
def test_illegal_ownership_and_domain_access(source):
    with pytest.raises(IRBuildError):
        build(source)


def test_bridge_module_mismatch():
    data = configuration()
    data['module'] = 'other'
    with pytest.raises(IRBuildError, match='module'):
        build(data=data)


def test_serialized_invalid_bridge():
    module = build()
    bad = replace(module, bridges=(replace(module.bridges[0], symbol='missing'), *module.bridges[1:]))
    with pytest.raises(IRValidationError):
        validate_ir(bad)


@pytest.mark.parametrize('field,value', [('hysteresis', True), ('pointer', 3), ('direction', 'unknown'),
                                        ('value_map', [[True, 0]]), ('threshold', float('inf'))])
def test_serialized_bridge_fields_are_strict(field, value):
    document = json.loads(render_ir_json(build()))
    bridge = document['bridges'][1 if field == 'value_map' else 0]
    bridge[field] = value
    with pytest.raises(IRValidationError):
        parse_ir_json(json.dumps(document))


def test_event_variable_initializers_are_rejected():
    with pytest.raises(IRBuildError):
        build(SOURCE.replace('integer sense;', 'integer sense = 0;'))


def test_mixed_shared_parameter_in_event():
    module = build(SOURCE.replace('integer reacted;', 'real reacted;').replace('reacted = 1', 'reacted = conductance * 1000'))
    assert module.schema_version == '1.8'


def test_source_location_of_cross_domain_failure():
    with pytest.raises(IRBuildError) as caught:
        build(SOURCE.replace('conductance * V(out)', 'reacted * V(out)'))
    assert caught.value.diagnostic.span.path == 'model.vams'
    assert caught.value.diagnostic.span.start.line == 7


def test_unused_electrical_invalid_domain_is_rejected():
    module = build(SOURCE.replace('electrical out;', 'electrical out; electrical unused;'))
    declarations = tuple(replace(d, domain=Domain.EVENT)
                         if d.name == 'unused' else d for d in module.declarations)
    with pytest.raises(IRValidationError):
        validate_ir(replace(module, declarations=declarations))


def test_analog_only_parameter_expression_remains_supported():
    module = build(SOURCE.replace('conductance = 0.001', 'conductance = 1.0 / 1000'))
    assert module.schema_version == '1.8'
