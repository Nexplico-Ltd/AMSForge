# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Supported source cross forms and explicit refusal of broader semantics."""
from dataclasses import replace
import json
import pytest
from amsforge.bridges.config import parse_bridge_config
from amsforge.ir import IRBuildError, render_ir_json, parse_ir_json
from tests.cross_helpers import cross_config, SOURCE
from tests.ir.test_project_ir import build


def test_project_cross_compiles_with_zero_baseline_and_exact_span(tmp_path):
    m=build(tmp_path,SOURCE,parse_bridge_config(json.dumps(cross_config()),'bridges.json'))
    assert m.schema_version=='1.12'
    assert m.cross_states[0].initial_value==0
    assert m.cross_events[0].threshold.literal_value==.9
    span=m.cross_events[0].span
    assert SOURCE[span.start.offset:span.end.offset]=='cross(V(clk)-vth,+1)'
    assert parse_ir_json(render_ir_json(m))==m


def test_project_cross_analysis_does_not_require_execution_bindings(tmp_path):
    assert build(tmp_path,SOURCE,analysis_only=True).cross_events
    with pytest.raises(IRBuildError): build(tmp_path,SOURCE)


@pytest.mark.parametrize('event',[
 '@(cross(V(clk)-vth)) count=1;',
 '@(cross(V(clk)-vth,2)) count=1;',
 '@(cross(V(clk)-vth,1.0)) count=1;',
 '@(cross(V(clk)-vth,+1,1p)) count=1;',
 '@(cross(V(clk)*2-vth,+1)) count=1;',
 '@(cross(V(clk)-count,+1)) count=1;',
 '@(cross(V(clk)-vth,+1)) count<=1;',
 '@(cross(V(clk)-vth,+1)) #1 count=1;',
 '@(cross(V(clk)-vth,+1)) count=V(clk);',
 '@(cross(V(clk)-vth,+1)) V(clk)<+1;',
 '@(cross(V(clk)-vth,+1)) @(cross(V(clk)-vth,-1)) count=1;',
 'if (count) @(cross(V(clk)-vth,+1)) count=1;',
 '@(cross(V(clk)-vth,+1) or cross(V(clk)-vth,-1)) count=1;',
 '@(cross(V(clk)-vth,+1)) count[0]=1;',
])
def test_project_cross_rejects_unsupported_source_forms(tmp_path,event):
    src=SOURCE.replace('@(cross(V(clk)-vth,+1)) count=count+1;',event)
    with pytest.raises(IRBuildError) as error: build(tmp_path,src,analysis_only=True)
    assert error.value.diagnostic.span.path==str(tmp_path/'source.vams')


def test_cross_specialization_preserves_two_instance_origins(tmp_path):
    src='''module child(clk); input clk; electrical clk; parameter real vth=.9;
 integer count; analog begin @(cross(V(clk)-vth,+1)) count=count+1; end endmodule
 module top(clk); input clk; electrical clk; child #(.vth(.8)) a(.clk(clk)); child #(.vth(1.0)) b(.clk(clk)); endmodule'''
    m=build(tmp_path,src,analysis_only=True)
    assert [c.threshold.literal_value for c in m.cross_events]==[.8,1.0]
    assert len({c.id for c in m.cross_events})==2
    origins={o.id:o for o in m.origins}
    assert [origins[c.origin_id].instance_path for c in m.cross_events]==[('top','a'),('top','b')]


@pytest.mark.parametrize('extra',['initial count=1;', 'analog begin count=1.0; end'])
def test_cross_rejects_mixed_state_ownership(tmp_path,extra):
    with pytest.raises(IRBuildError): build(tmp_path,SOURCE.replace('end endmodule','end '+extra+' endmodule'),analysis_only=True)
