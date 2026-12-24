# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
import json
import pytest
from amsforge.bridges.config import parse_bridge_config, render_bridge_config, BridgeConfigError
from tests.cross_helpers import cross_config


def test_cross_endpoint_roundtrip():
    c=parse_bridge_config(json.dumps(cross_config()),'bridges.json')
    assert c.cross_endpoints[0].target=='top.clk'
    assert c.cross_endpoints[0].observation=='model_output'
    assert parse_bridge_config(render_bridge_config(c),'bridges.json').cross_endpoints==c.cross_endpoints


@pytest.mark.parametrize('damage',['version','duplicate','mode','unknown','missing','tolerance','tie'])
def test_invalid_cross_configuration_reports_pointer(damage):
    c=cross_config();ng=c['backends']['ngspice']
    if damage=='version':
        c['schema_version']='1.0';del c['bridges']['sampled_real'];del ng['sampled_real']
    elif damage=='duplicate': ng['cross']*=2
    elif damage=='mode': ng['cross'][0]['observation']='capacitor_state'
    elif damage=='unknown': ng['cross'][0]['extra']=1
    elif damage=='missing': del ng['cross'][0]['node']
    elif damage=='tolerance': c['runtime']['event_time_tolerance_seconds']=dict(numerator=1,denominator=10**12)
    else: c['runtime']['settle_d2a_before_a2d']=True
    with pytest.raises(BridgeConfigError) as error:parse_bridge_config(json.dumps(c),'bridges.json')
    assert error.value.pointer.startswith('/')
