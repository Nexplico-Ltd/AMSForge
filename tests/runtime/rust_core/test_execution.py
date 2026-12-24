# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
import pytest
from .test_lower import build
from .reference import capture_python, capture_native
pytestmark=pytest.mark.rust_native


@pytest.mark.parametrize('body',[
 'initial begin x=1; x<=x+2; x=7; #0 y=x; #2 x=9; end',
 'initial begin x=-2147483648; #1 x=x+1; end',
 'initial begin x=1; #1 x=2; #0 x<=3; end',
 'always begin x=1; #1 x<=2; end',
])
def test_initial_delays_and_nba_match_python(body):
    module=build('module m; integer x,y; '+body+' endmodule')
    native,_=capture_native(module,(0,1,4))
    assert native==capture_python(module,(0,1,4))


@pytest.mark.parametrize('body',[
 'initial begin x=0; if (x && y) x=9; else x=2; case (x) 1: y=7; 2: y=8; default: y=9; endcase end',
 'initial begin x=1; if (!(x==2) && (1 || y)) y=4; end',
])
def test_branch_case_short_circuit_match_python(body):
    module=build('module m; integer x,y; '+body+' endmodule')
    native,_=capture_native(module,(3,))
    assert native==capture_python(module,(3,))


def test_pause_resume_and_inclusive_horizon():
    module=build('module m; integer x; initial begin x=1; #2 x<=3; #0 x=4; #1 x=5; end endmodule')
    a,_=capture_native(module,(0,2))
    b,_=capture_native(module,(2,))
    assert a==b==capture_python(module,(2,))
    assert a['state']['x']==4


@pytest.mark.parametrize('body', ['initial y=x;', 'initial begin x=2147483647; x=x+1; end',
                                 'initial begin x=1; #0 y=x+2147483647; end'])
def test_failure_prefix_and_terminal_resume(body):
    module=build('module m; integer x,y; '+body+' endmodule')
    native,core=capture_native(module,(3,))
    assert native==capture_python(module,(3,))
    with pytest.raises(ValueError,match='terminal'): core.advance(4)
