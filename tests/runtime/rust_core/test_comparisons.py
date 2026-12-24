# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
import pytest
from tests.runtime.rust_core.test_lower import build
from tests.runtime.rust_core.reference import capture_native,capture_python
pytestmark=pytest.mark.rust_native

@pytest.mark.parametrize('operator,left,right,expected',[
    ('==',2,2,1),('==',2,3,0),('!=',2,3,1),('!=',2,2,0),
    ('<',2,3,1),('<',2,2,0),('<=',2,2,1),('<=',3,2,0),
    ('>',3,2,1),('>',2,2,0),('>=',2,2,1),('>=',2,3,0)])
def test_comparison_literal_expected_outcomes(operator,left,right,expected):
    module=build(f'module m; integer x; initial if ({left}{operator}{right}) x=1; else x=0; endmodule')
    native,_=capture_native(module,(0,))
    assert native==capture_python(module,(0,))
    assert native['state']['x']==expected

from pathlib import Path
@pytest.mark.parametrize('name',['edge_clock','nonblocking_assignments','independent_initials','integer_delays','event_conditionals','recurring_always'])
def test_existing_legacy_fixtures_match_reference(name):
    source=Path('tests/runtime/fixtures')/(name+'.vams')
    module=build(source.read_text())
    native,_=capture_native(module,(0,1,2,5,12))
    assert native==capture_python(module,(0,1,2,5,12))


def test_legacy_process_conflict_remains_rejected():
    from amsforge.ir.build import IRBuildError
    source=Path("tests/runtime/fixtures/process_order_conflict.vams")
    with pytest.raises(IRBuildError,match="process-order conflict"):build(source.read_text())
