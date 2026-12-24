# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import hashlib
import json
from pathlib import Path
import pytest
from tests.cp_pll_workspace import sources_for_tests
from benchmarks.cp_pll.reference.pfd import pfd_reference
from benchmarks.cp_pll.reference.divider import divider_reference
from benchmarks.cp_pll.reference.vco import vco_reference
from amsforge.elaboration import elaborate_project
from amsforge.project import load_project
from amsforge.ir.build_project import build_project_ir
from amsforge.ir import IRBuildError
from amsforge.runtime.event_executor import execute_event_ir

ROOT = Path(__file__).parents[2] / 'benchmarks/cp_pll'


def run_block(tmp_path, name, declarations, stimulus, ports, override=''):
    (tmp_path/'block.vams').write_bytes((sources_for_tests()/'adapted'/f'{name}.vams').read_bytes())
    (tmp_path/'top.vams').write_text(f'module top; {declarations}\n{name} {override} u({ports});\n{stimulus}\nendmodule')
    manifest=tmp_path/'project.json'
    manifest.write_text(json.dumps(dict(schema_version='1.0',top='top',sources=['top.vams','block.vams'])))
    design=elaborate_project(load_project(manifest))
    ir=build_project_ir(design)
    aliases={a.original_symbol:a.symbol for a in design.aliases if a.instance_path==('top',)}
    return ir,aliases


def assignments(ir,aliases,until,selected):
    rows=map(json.loads,execute_event_ir(ir,until_tick=until).assignments_ndjson.splitlines())
    names={aliases[n]:n for n in selected}
    return tuple((r['tick'],names[r['target']],r['value']) for r in rows if r['target'] in names)


def input_stimulus(edges):
    commands=[];previous=0
    for tick,name in edges:
        commands.append(f'#{tick-previous} {name}=1; #1 {name}=0;')
        previous=tick+1
    return 'initial begin '+' '.join(commands)+' end'


@pytest.mark.parametrize('edges',[
    ((10000,'ref'),),((10000,'fb'),),
    ((10000,'ref'),(10000,'fb')),
    ((10000,'ref'),(110000,'fb'),(210000,'ref')),
    ((10000,'ref'),(110000,'fb'),(410000,'ref')),
])
def test_pfd_matches_independent_reset_order(tmp_path,edges):
    # Separate initial processes preserve coincident active-region inputs.
    stimulus='\n'.join(input_stimulus(tuple((t,n) for t,n in edges if n==name)) for name in ('ref','fb') if any(n==name for _,n in edges))
    ir,aliases=run_block(tmp_path,'pfd','integer ref=0,fb=0,up,dn;',stimulus,'.ref(ref),.fb(fb),.up(up),.dn(dn)')
    assert assignments(ir,aliases,1000000,('up','dn'))==pfd_reference(edges)


def test_pfd_reference_explicit_output_and_reset_delays():
    assert pfd_reference(((10000,'ref'),))==((90000,'up',1),)
    assert pfd_reference(((10000,'ref'),(10000,'fb')))==(
        (90000,'up',1),(90000,'dn',1),(390000,'up',0),(390000,'dn',0))
    assert pfd_reference(((10000,'ref'),(110000,'fb'),(410000,'ref')))==(
        (90000,'up',1),(190000,'dn',1),(490000,'up',0),(490000,'dn',0))


def test_divider_ratio_and_captured_delay(tmp_path):
    edges=tuple(100000*i for i in range(1,201))
    ir,aliases=run_block(tmp_path,'divider','integer clk=0,out;',input_stimulus(tuple((t,'clk') for t in edges)),'.clk_in(clk),.clk_out(out)')
    got=assignments(ir,aliases,20100000,('out',))
    expected=divider_reference(edges,200)
    assert tuple((t,v) for t,_,v in got)==expected==((10050000,1),(20050000,0))


@pytest.mark.parametrize('n',[0,1,3,-2])
def test_divider_rejects_invalid_ratio(tmp_path,n):
    with pytest.raises(ValueError):divider_reference((1000,),n)
    ir_error=None
    try:run_block(tmp_path,'divider','integer clk=0,out;','','.clk_in(clk),.clk_out(out)',f'#(.N({n}))')
    except IRBuildError as error:ir_error=error
    assert ir_error is not None and 'constant' in str(ir_error)


@pytest.mark.parametrize('control,half',[(0.,50227),(.9,50000),(1.8,49777)])
def test_vco_fixed_control_and_held_pending_edge(tmp_path,control,half):
    # The physical bridge owns control_sample; here a test driver supplies it.
    source=(sources_for_tests()/'adapted/vco.vams').read_text().replace('real control_sample;',f'real control_sample={control};')
    (tmp_path/'block.vams').write_text(source)
    (tmp_path/'project.json').write_text(json.dumps(dict(schema_version='1.0',top='vco',sources=['block.vams'])))
    design=elaborate_project(load_project(tmp_path/'project.json'))
    ir=build_project_ir(design)
    symbol=next(a.symbol for a in design.aliases if a.original_symbol=='clk_out')
    rows=map(json.loads,execute_event_ir(ir,until_tick=200000).assignments_ndjson.splitlines())
    ticks=tuple(r['tick'] for r in rows if r['target']==symbol)
    assert ticks==vco_reference(((0,control),),200000)==tuple(range(half,200001,half))


def test_vco_reference_holds_period_until_pending_edge():
    assert vco_reference(((0,.9),(10000,1.8)),150000)==(50000,99777,149554)


def test_adapted_inventory_hashes_are_complete():
    data=json.loads((ROOT/'closed_loop_provenance.json').read_text())
    for item in data['files']:
        if item['upstream_path']=='src/pll_top.vams':continue
        assert item['adaptations']
        assert hashlib.sha256((sources_for_tests()/item['adapted_path']).read_bytes()).hexdigest()==item['adapted_sha256']


def test_vco_model_holds_period_when_sample_changes(tmp_path):
    source=(sources_for_tests()/'adapted/vco.vams').read_text().replace('real control_sample;', 'real control_sample=0.9;').replace('  always begin', '  initial #10000 control_sample=1.8;\n  always begin')
    (tmp_path/'block.vams').write_text(source)
    manifest=tmp_path/'project.json'
    manifest.write_text(json.dumps(dict(schema_version='1.0',top='vco',sources=['block.vams'])))
    design=elaborate_project(load_project(manifest))
    ir=build_project_ir(design)
    symbol=next(a.symbol for a in design.aliases if a.original_symbol=='clk_out')
    rows=map(json.loads,execute_event_ir(ir,until_tick=150000).assignments_ndjson.splitlines())
    assert tuple(r['tick'] for r in rows if r['target']==symbol)==vco_reference(((0,.9),(10000,1.8)),150000)
