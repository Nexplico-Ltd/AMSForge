# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import json
import pytest
from amsforge.bridges.config import parse_bridge_config,render_bridge_config,BridgeConfigError
from amsforge.ir import IRBuildError,IRValidationError,render_ir_json,parse_ir_json
from tests.bridges.test_config import configuration
from tests.ir.test_project_ir import build


def sampled_configuration():
    data=configuration()
    data['schema_version']='1.1'
    data['bridges']['sampled_real']=[{'id':'sample','target':'control_sample','channel':'control',
      'quantity':'voltage','encoding':'real','sample':'arrival_snapshot'}]
    data['backends']['ngspice']['sampled_real']=[{'channel':'control','node':'cp_out'}]
    return data


def test_sample_configuration_round_trip():
    config=parse_bridge_config(json.dumps(sampled_configuration()),'sample.json')
    assert config.bridges[-1].direction=='sampled_real'
    assert config.sampled_real_endpoints[0].node=='cp_out'
    rendered=render_bridge_config(config)
    assert json.loads(rendered)['schema_version']=='1.1'
    assert render_bridge_config(parse_bridge_config(rendered,'sample.json'))==rendered


@pytest.mark.parametrize('change',[
    lambda d:d.update(schema_version='1.0'),
    lambda d:d['bridges']['sampled_real'][0].update(encoding='binary'),
    lambda d:d['bridges']['sampled_real'][0].update(sample='continuous'),
    lambda d:d['bridges']['sampled_real'][0].update(quantity='current'),
    lambda d:d['bridges']['sampled_real'][0].update(id='sense'),
    lambda d:d['bridges']['sampled_real'][0].update(target='sense'),
    lambda d:d['bridges']['sampled_real'][0].update(channel='sense'),
    lambda d:d['backends']['ngspice']['sampled_real'].clear(),
])
def test_sample_configuration_rejects_invalid_contract(change):
    data=sampled_configuration(); change(data)
    with pytest.raises(BridgeConfigError):parse_bridge_config(json.dumps(data),'sample.json')


def test_mixed_project_sample_owner_round_trip(tmp_path):
    data=sampled_configuration(); data['module']='top'
    data['bridges']['a2d']=[]; data['bridges']['d2a']=[]
    data['backends']['ngspice']['a2d']=[]; data['backends']['ngspice']['d2a']=[]
    config=parse_bridge_config(json.dumps(data),'sample.json')
    ir=build(tmp_path,'module top; electrical p; real control_sample,x; analog begin V(p)<+0.0; end initial x=control_sample; endmodule',config)
    encoded=render_ir_json(ir)
    assert render_ir_json(parse_ir_json(encoded))==encoded
    raw=json.loads(encoded)
    target=next(d for d in raw['declarations'] if d['name']==ir.bridges[0].symbol)
    target['value_type']='integer'
    with pytest.raises(IRValidationError):parse_ir_json(json.dumps(raw))


def test_empty_configuration_11_keeps_explicit_version():
    data=sampled_configuration()
    data['bridges']['sampled_real']=[]
    data['backends']['ngspice']['sampled_real']=[]
    config=parse_bridge_config(json.dumps(data),'sample.json')
    assert json.loads(render_bridge_config(config))['schema_version']=='1.1'
