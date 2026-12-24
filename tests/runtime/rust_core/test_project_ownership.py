# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""ADR-019 ownership is preserved without relaxing the public validator."""
import pytest
from amsforge.ir import IRBuildError
from .project_cases import project_module
from .reference import capture_native,capture_python
from tests.runtime.test_computed_delays import variable
pytestmark=pytest.mark.rust_native


def test_111_initialization_and_complementary_owners(tmp_path):
    module=project_module(tmp_path,'''module top; integer clock=0,flag=0,seen=0;
      initial begin #1 clock=1; #1 clock=0; #1 clock=1; end
      always @(negedge clock) flag=1;
      always @(posedge clock) begin seen=flag; flag=0; #1; end endmodule''')
    assert module.schema_version=='1.11'
    native,_=capture_native(module,(0,1,2,3))
    assert native==capture_python(module,(3,))
    assert native['state'][variable(module,'seen')]==1
    assert native['state'][variable(module,'flag')]==0


@pytest.mark.parametrize('second',[
    'always @(negedge clock) flag=0;',
    'always @(posedge other_clock) flag=0;',
    'always @(posedge clock) begin #1; flag=0; end',
    'always @(posedge clock) flag<=0;',
    'always @(posedge clock) begin flag=0; clock=0; end',
    'always @(posedge clock) flag=0; initial flag=1;',
])
def test_invalid_ownership_rejected_before_native_dispatch(tmp_path,second):
    with pytest.raises(IRBuildError,match='multiple'):
        project_module(tmp_path,f'module top; integer clock=0,other_clock=0,flag=0; always @(negedge clock) flag=1; {second} endmodule')
