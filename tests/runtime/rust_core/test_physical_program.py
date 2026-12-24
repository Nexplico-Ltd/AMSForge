# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
import json
from fractions import Fraction
import pytest
from amsforge.runtime.physical_time import CosimConfig
from amsforge.runtime.event_values import EventExecutionError
from amsforge.runtime.rust_core.physical_lower import lower_physical
from amsforge.ir.partition import partition_mixed_ir
from tests.ir.test_cross_ir import cross_ir
from tests.runtime.rust_core.test_lower import build

def test_cross_projection_retains_proof_owned_state_and_body():
    m=partition_mixed_ir(cross_ir()).event
    lowered=lower_physical(m,CosimConfig(Fraction(1),Fraction(3)),())
    data=json.loads(lowered.payload)
    assert data['schema']=='1.12'
    assert data['processes'][0]['kind']=='cross'
    assert data['physical']['monitors'][0]['node']=='clk'
    assert data['physical']['owned'][0]['initial']=={'$integer':'0'}
    assert data['physical']['electrical'][0]['name']=='clk'
    assert m.cross_events[0].span in lowered.spans

def test_external_writer_is_rejected_in_lowering():
    m=build('module m; integer clk,y; initial clk=0; always @(posedge clk) y=1; endmodule')
    with pytest.raises(EventExecutionError,match='writer'):
        lower_physical(m,CosimConfig(Fraction(1),Fraction(3)),('clk',))
