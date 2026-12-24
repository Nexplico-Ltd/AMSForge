# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
import json
from dataclasses import replace
import pytest
from amsforge.frontend.analyzer import analyze_text
from amsforge.ir import build_event_ir
from amsforge.runtime.event_values import EventExecutionError


def build(source):
    return build_event_ir(analyze_text(source, 'rust-test.vams'))


@pytest.mark.parametrize('body,version', [
    ('initial x=1;', '1.2'), ('initial begin #1 x=1; end', '1.3'),
    ('initial x<=1;', '1.4'), ('initial if (1) x=1; else x=2;', '1.5'),
    ('always begin #1 x=1; end', '1.6'),
    ('initial x=0; always @(posedge x) y=1;', '1.7')])
def test_lower_supports_legacy_schemas_and_basic_project_110(body,version):
    from amsforge.runtime.rust_core.lower import lower_eligible
    module = build('module m; integer x,y; '+body+' endmodule')
    lowered = lower_eligible(module)
    data = json.loads(lowered.payload)
    assert data['schema'] == version
    assert data['name'] == 'm'
    assert lowered.payload == lower_eligible(module).payload
    assert lowered.spans[0] == module.span


def test_source_and_origin_identity_survive_lowering(tmp_path):
    from tests.integration.test_project_cli import fixture
    from amsforge.project import load_project
    from amsforge.project_commands import compile_project
    from amsforge.runtime.rust_core.lower import lower_eligible
    module = compile_project(load_project(fixture(tmp_path,'module top; integer x=0; always begin x=x+1; #1; end endmodule')),None)
    assert module.schema_version == '1.10'
    lowered = lower_eligible(module)
    data = json.loads(lowered.payload)
    assert data['schema']=='1.10'
    assert data['declarations'][0]['origin']==module.declarations[0].origin_id
    assert data['processes'][0]['id']==module.event_processes[0].id
    assert module.event_processes[0].span in lowered.spans


def test_hidden_delayed_update_is_lowered_and_not_elided(tmp_path):
    from amsforge.runtime.rust_core.lower import lower_eligible
    module=_project(tmp_path,'module top; integer x; initial if (0) x <= #(1+1) 2; else x=1; endmodule')
    node=module.event_processes[0].statements[0].then_statements[0]
    lowered=lower_eligible(module)
    data=json.loads(lowered.payload)
    assert any(s['op']=='delayed_update' for b in data['blocks'] for s in b)
    assert node.span in lowered.spans


def test_accepts_event_only_schema_111(tmp_path):
    from amsforge.runtime.rust_core.lower import lower_eligible
    from tests.integration.test_project_cli import fixture
    from amsforge.project import load_project
    from amsforge.project_commands import compile_project
    module=compile_project(load_project(fixture(tmp_path,'module top; integer x; initial x=1 & 1; endmodule')),None)
    assert module.schema_version=='1.11'
    assert json.loads(lower_eligible(module).payload)['schema']=='1.11'


def test_invalid_ir_is_rejected_before_eligibility():
    from amsforge.runtime.rust_core.lower import lower_eligible
    from amsforge.ir.validate import IRValidationError
    module=replace(build('module m; integer x; initial x=1; endmodule'),schema_version='1.12')
    with pytest.raises(IRValidationError): lower_eligible(module)


def _project(tmp_path,text):
    from tests.integration.test_project_cli import fixture
    from amsforge.project import load_project
    from amsforge.project_commands import compile_project
    return compile_project(load_project(fixture(tmp_path,text)),None)


def test_schema_111_preserves_expression_source_span(tmp_path):
    from amsforge.runtime.rust_core.lower import lower_eligible
    module=_project(tmp_path,'module top; integer x; initial x=1 & 1; endmodule')
    expr=module.event_processes[0].statements[0].value
    lowered=lower_eligible(module)
    assert module.schema_version=='1.11'
    assert expr.span in lowered.spans
    assert expr.span!=module.span


def test_change_and_multiple_sensitivities_preserve_trigger_spans(tmp_path):
    from amsforge.runtime.rust_core.lower import lower_eligible
    module=_project(tmp_path,'module top; integer x=0,y=0,z=0; always @(x or posedge y) z=1; endmodule')
    process=module.event_processes[0]
    lowered=lower_eligible(module)
    data=json.loads(lowered.payload)
    assert [t['edge'] for t in data['processes'][0]['triggers']]==['change','posedge']
    assert all(t.span in lowered.spans for t in process.triggers)


def test_protocol4_shape_preserves_legacy_execution():
    from amsforge.runtime.rust_core.lower import lower_eligible
    module = build('module m; integer x; initial begin x=1; #2 x=3; end endmodule')
    data = json.loads(lower_eligible(module).payload)
    assert data['protocol'] == 4
    assert data['processes'][0]['triggers'] == []
    assert 'trigger' not in data['processes'][0]
    assert all(row['ticks_expr'] is None for block in data['blocks'] for row in block)
