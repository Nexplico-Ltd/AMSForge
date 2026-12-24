# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
from fractions import Fraction
import json
from amsforge.runtime.physical_time import CosimConfig
from tests.runtime.rust_core.test_lower import build


def test_physical_lower_preserves_exact_config_and_sources():
    from amsforge.runtime.rust_core.physical_lower import lower_physical
    module = build("module m; integer x,clk,y; always @(posedge clk) y=1; initial begin x=0; #1 x=1; #1 x=2; end endmodule")
    lowered = lower_physical(module, CosimConfig(Fraction(1,3), Fraction(2,3)), ())
    payload = json.loads(lowered.payload)
    assert payload['protocol'] == 4
    assert payload['physical']['period'] == ['1','3']
    assert payload['physical']['horizon'] == ['2','3']
    assert payload['physical']['tolerance'] == ['0','1']
    assert module.span == lowered.spans[0]
