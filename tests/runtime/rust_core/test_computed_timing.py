# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Computed delays retain captured timing, exact ticks, and progress checks."""
import pytest
from .project_cases import project_module
from .reference import capture_python, capture_native
pytestmark = pytest.mark.rust_native


def test_computed_delay_captures_on_arrival(tmp_path):
    module = project_module(tmp_path, 'module top; integer n=1,x=0; initial #(n+2) x=1; initial #1 n=0; endmodule')
    resumed, _ = capture_native(module, (0, 1, 3))
    direct, _ = capture_native(module, (3,))
    assert resumed == direct == capture_python(module, (3,))
    assert resumed['assignments'][-1]['tick'] == 3


def test_computed_zero_resumes_next_delta(tmp_path):
    module = project_module(tmp_path, 'module top; integer n=0,x=0; initial #n x=1; endmodule')
    native, _ = capture_native(module, (0,))
    assert native == capture_python(module, (0,))
    assert native['assignments'][0]['delta'] == 1


@pytest.mark.parametrize('body', [
    'integer n=0,x=0; always begin x=x+1; #n; end',
    'integer x; initial #(-1) x=1;',
    'integer n,x; initial #n x=1;',
])
def test_dynamic_loop_requires_positive_progress(tmp_path, body):
    module = project_module(tmp_path, f'module top; {body} endmodule')
    native, core = capture_native(module, (5,))
    assert native == capture_python(module, (5,))
    assert native['error'] is not None
    with pytest.raises(ValueError, match='terminal'):
        core.advance(6)


def test_literal_delay_above_u64_remains_exact(tmp_path):
    tick = 18446744073709551617
    module = project_module(tmp_path, f'module top; integer x; initial begin #{tick} x=1; #(1+1) x=2; end endmodule')
    native, _ = capture_native(module, (tick, tick+2))
    assert native == capture_python(module, (tick+2,))
    assert [row['tick'] for row in native['assignments']] == [tick, tick+2]


def test_unreachable_computed_delay_is_validated_and_not_executed(tmp_path):
    module = project_module(tmp_path, 'module top; integer x; initial if (0) #(-1) x=2; else x=1; endmodule')
    native, _ = capture_native(module, (0,))
    assert native == capture_python(module, (0,))
    assert native['error'] is None
