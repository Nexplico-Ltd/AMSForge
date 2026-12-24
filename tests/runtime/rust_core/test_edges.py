# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
import pytest
from .test_lower import build
from .reference import capture_python,capture_native
pytestmark=pytest.mark.rust_native


@pytest.mark.parametrize('source',[
 'module m; integer clk,q; initial begin clk=0; #1 clk=1; clk=0; clk=1; #2 clk=0; #1 clk=1; end always @(posedge clk) q=1; endmodule',
 'module m; integer clk,q,r; initial begin clk=0; #1 clk<=1; #1 clk<=0; end always @(posedge clk) q=1; always @(negedge clk) r=2; endmodule',
 'module m; integer clk,q; initial begin clk=0; #1 clk=1; #1 clk=0; #1 clk=1; end always @(posedge clk) begin q=1; #3 q=2; end endmodule',
 'module m; integer clk,q; initial begin clk=0; #1 clk=2; end always @(posedge clk) q=1; endmodule',
])
def test_edge_baseline_coalescing_and_rearm(source):
    module=build(source)
    native,_=capture_native(module,(0,1,3,8),max_records=1)
    assert native==capture_python(module,(0,1,3,8))


def test_nba_edge_runs_next_delta():
    module=build('module m; integer clk,q; initial begin clk=0; #1 clk<=1; end always @(posedge clk) q=3; endmodule')
    native,_=capture_native(module,(1,))
    assert native==capture_python(module,(1,))
    assert native['assignments'][-1]['delta']==1


def test_project_110_pending_edge_rules(tmp_path):
    from tests.integration.test_project_cli import fixture
    from amsforge.project import load_project
    from amsforge.project_commands import compile_project
    module=compile_project(load_project(fixture(tmp_path,
        'module top; integer clk=0,q=0; always begin #1 clk=1; #1 clk=0; end '
        'always @(posedge clk) begin q=q+1; #4 q=q+1; end endmodule')),None)
    assert module.schema_version=='1.10'
    native,_=capture_native(module,(0,2,5,10),max_records=1)
    assert native==capture_python(module,(0,2,5,10))
