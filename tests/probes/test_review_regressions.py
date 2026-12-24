# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from dataclasses import replace
from pathlib import Path
import json
import sys
import pytest
from amsforge.cli import main
from amsforge.probes import (
    ProbeContext, ProbeConfig, ProbeRequest, build_probe_environment,
    standard_operations, validate_probes, check_probe_plan,
)


def validate(context,selector,operation,deck):
    return validate_probes(context,ProbeConfig((ProbeRequest(selector,operation),)),
        registry=standard_operations(),environment=build_probe_environment(context,deck_bytes=deck))


def test_native_voltage_remapping_requires_approval(mixed_context):
    plan=validate(mixed_context,'top.p','voltage',b'N1 out af_instance\n').probe_plan
    result=check_probe_plan(mixed_context,plan,registry=standard_operations(),
        environment=build_probe_environment(mixed_context,deck_bytes=b'N1 other af_instance\n'))
    assert result.status=='approval_required'
    assert any(c.change_type=='backend_binding_changed' for c in result.pending_plan.changes)
    assert 'other' not in str(result.pending_plan.candidate.bindings)


@pytest.mark.parametrize('node,extra', [('nonexistent',b''),('out',b'Vdrive out 0 dc 0 external\n')])
def test_sampled_bridge_requires_state_proof_without_feedthrough(mixed_context,node,extra):
    bridges=replace(mixed_context.bridges,sampled_real_endpoints=(replace(mixed_context.bridges.sampled_real_endpoints[0],node=node),))
    context=ProbeContext(mixed_context.design,mixed_context.module,bridges)
    result=validate(context,'top.sample','bridge_value',b'N1 out af_instance\n'+extra)
    assert result.status=='invalid'
    assert any(d.code=='PROBE_CAPABILITY' for d in result.diagnostics)


def test_pure_analog_voltage_static_binding(make_context):
    context=make_context('module top(p); inout p; electrical p; analog begin V(p)<+1.0;end endmodule')
    assert validate(context,'top.p','voltage',b'N1 out af_instance\n').status=='valid'


def test_unrelated_invalid_analog_deck_does_not_block_event_probe(mixed_context):
    assert validate(mixed_context,'top.clk','event_value',b'garbage\n').status=='valid'
    result=validate(mixed_context,'top.p','voltage',b'garbage\n')
    assert result.status=='invalid' and result.diagnostics[0].code=='PROBE_CAPABILITY'


@pytest.mark.parametrize('discriminator',[[],{},None,3])
def test_cli_rejects_wrong_saved_discriminator(make_context,tmp_path,capsys,discriminator):
    context=make_context();project=context.design.sources[0].path.parent/'project.json'
    config=tmp_path/'probes.json';config.write_text(json.dumps({'schema_version':'1.0','probes':[{'select':'top.x','operation':'event_value'}]}))
    saved=tmp_path/'saved.json';saved.write_text(json.dumps({'_type':discriminator}))
    assert main(['probe','validate','--project',str(project),'--config',str(config),
                 '--previous-plan',str(saved),'--format','json'])==2
    assert json.loads(capsys.readouterr().out)['status']=='invalid'


def test_invalid_python_requests_aggregate_diagnostics(make_context):
    context=make_context()
    config=ProbeConfig((ProbeRequest(42,'event_value'),ProbeRequest('top.missing','event_value')))
    result=validate_probes(context,config,registry=standard_operations(),environment=build_probe_environment(context,deck_bytes=None))
    assert result.status=='invalid'
    assert {d.code for d in result.diagnostics}=={'PROBE_SELECTOR_SYNTAX','PROBE_NOT_FOUND'}


@pytest.fixture
def feedback_context(make_context):
    from amsforge.bridges.config import parse_bridge_config
    root=Path(__file__).parents[1]/'integration'/'fixtures'
    source=(root/'mixed_rc_feedback.vams').read_text().replace('feedback','top')
    config=(root/'mixed_rc_feedback.bridges.json').read_text().replace('feedback','top').replace('"id": "sense"','"id": "observe"')
    return make_context(source,parse_bridge_config(config,'bridges.json'))


@pytest.mark.parametrize('source', [b'',b'Idrive stimulus 0 dc 0 external\n',b'Vdrive stimulus 0 dc 0\n',b'Vdrive stimulus 0 dc nan external\n',b'Vdrive stimulus 0 dc 0 external\nVdrive stimulus 0 dc 1 external\n'])
def test_d2a_bridge_requires_unique_external_source_of_declared_kind(feedback_context,source):
    result=validate(feedback_context,'top.drive','bridge_value',b'N1 stimulus out af_instance\n'+source)
    assert result.status=='invalid'


def test_explicit_capacitor_and_external_source_bridge_proof(feedback_context):
    deck=b'N1 stimulus out af_instance\nCstate out 0 1e-12\nVdrive stimulus 0 dc 0 external\n'
    for selector in ('top.observe','top.drive'):
        assert validate(feedback_context,selector,'bridge_value',deck).status=='valid'
    assert validate(feedback_context,'top.observe','bridge_value',deck.replace(b'Cstate out 0 1e-12\n',b'')).status=='invalid'


@pytest.mark.parametrize('mode,node',[('model_output','out'),('ideal_source','stimulus')])
def test_a2d_explicit_observation_topology(make_context,feedback_context,mode,node):
    source=(Path(__file__).parents[1]/'integration'/'fixtures'/'mixed_rc_feedback.vams').read_text().replace('feedback','top')
    source=source.replace('I(stimulus, out) <+ conductance * V(stimulus, out);','V(out) <+ 1.0;')
    bridges=replace(feedback_context.bridges,a2d_endpoints=(replace(feedback_context.bridges.a2d_endpoints[0],node=node,observation=mode),))
    context=make_context(source,bridges)
    deck=b'N1 stimulus out af_instance\nVdrive stimulus 0 dc 0 external\n'
    assert validate(context,'top.observe','bridge_value',deck).status=='valid'
    assert validate(context,'top.observe','bridge_value',deck+f'Vparallel {node} 0 dc 1\n'.encode()).status=='invalid'
    assert validate(context,'top.observe','bridge_value',deck+b'.include external.cir\n').status=='invalid'


def test_bridge_endpoint_remapping_requires_approval(mixed_context):
    previous=validate(mixed_context,'top.sample','bridge_value',b'N1 out af_instance\n').probe_plan
    bridges=replace(mixed_context.bridges,sampled_real_endpoints=(replace(mixed_context.bridges.sampled_real_endpoints[0],node='other'),))
    context=ProbeContext(mixed_context.design,mixed_context.module,bridges)
    result=check_probe_plan(context,previous,registry=standard_operations(),
        environment=build_probe_environment(context,deck_bytes=b'N1 other af_instance\n'))
    assert result.status=='approval_required'
    assert any(c.change_type=='backend_binding_changed' for c in result.pending_plan.changes)


def test_cli_deep_saved_json_is_validation_failure(make_context,tmp_path,capsys):
    context=make_context();project=context.design.sources[0].path.parent/'project.json'
    config=tmp_path/'probes.json';config.write_text(json.dumps({'schema_version':'1.0','probes':[{'select':'top.x','operation':'event_value'}]}))
    depth=max(20_000,sys.getrecursionlimit()+100)
    saved=tmp_path/'saved.json';saved.write_text('{"_type":"ValidatedProbePlan","unknown":'+'['*depth+'0'+']'*depth+'}')
    assert main(['probe','validate','--project',str(project),'--config',str(config),
                 '--previous-plan',str(saved),'--format','json'])==2
    assert json.loads(capsys.readouterr().out)['status']=='invalid'


def test_cli_internal_failure_is_structured_execution_error(make_context,capsys,monkeypatch):
    import amsforge.probes.commands as commands
    context=make_context();project=context.design.sources[0].path.parent/'project.json'
    def fail(*args,**kwargs):raise RuntimeError('injected internal failure')
    monkeypatch.setattr(commands,'get_signal_inventory',fail)
    assert main(['probe','list','--project',str(project),'--format','json'])==1
    result=json.loads(capsys.readouterr().out)
    assert result['status']=='invalid' and result['diagnostics'][0]['code']=='PROBE_INTERNAL'
