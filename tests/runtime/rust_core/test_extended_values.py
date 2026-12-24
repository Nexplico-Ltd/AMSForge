# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Checked project arithmetic must agree with the independent Python executor."""
import json
import struct
import pytest
from .project_cases import project_module
from .reference import capture_native, capture_python
from .test_error_parity import assert_parity

pytestmark = pytest.mark.rust_native


@pytest.mark.parametrize('expression,expected', [
    ('-7/2', -3), ('7/-2', -3), ('$ceil(3.1)', 4),
    ('$ceil(0.5/1e10/1e-15)', 50000), ('-3 & 7', 5),
    ('-3 | 2', -1), ('-3 ^ 7', -6), ('-8 >> 2', -2),
    ('1 << 0', 1), ('-1 << 31', -2147483648), ('-1 >> 31', -1),
])
def test_extended_numeric_results_and_real_bits(tmp_path, expression, expected):
    module = project_module(tmp_path, f'module top; integer x; initial x={expression}; endmodule')
    native, _ = capture_native(module, (0,))
    assert native == capture_python(module, (0,))
    assert list(native['state'].values()) == [expected]


@pytest.mark.parametrize('expression,expected', [('7/2.0', 3.5), ('-0.0/2.0', -0.0), ('0.0/-2.0', -0.0)])
def test_real_division_preserves_bits(tmp_path, expression, expected):
    module = project_module(tmp_path, f'module top; real x; initial x={expression}; endmodule')
    native, _ = capture_native(module, (0,))
    reference = capture_python(module, (0,))
    assert native == reference
    assert struct.pack('>d', next(iter(native['state'].values()))) == struct.pack('>d', expected)


@pytest.mark.parametrize('body', [
    'integer x; initial x=-2147483648/-1;',
    'integer x; initial x=1/0;',
    'real x; initial x=1.0/0.0;', 'real x; initial x=1.0/-0.0;',
    'real x; initial x=1e308/1e-308;',
    'integer x; initial x=$ceil(2147483648.0);',
    'integer x; initial x=1 << 31;', 'integer x; initial x=1 << -1;',
    'integer x; initial x=1 >> 32;',
    'integer x,y; initial begin x=7; x=y/0; end',
])
def test_numeric_error_precedence_and_spans(tmp_path, body):
    module = project_module(tmp_path, f'module top; {body} endmodule')
    assert_parity(module)
    native, _ = capture_native(module, (0,))
    assert native == capture_python(module, (0,))


def test_extended_initializers_and_short_circuit(tmp_path):
    module = project_module(tmp_path, 'module top; parameter integer P=8/2; integer x=P,y; initial begin x=x&7; if (!(1/2) && (1 || y/0)) x=x+1; end endmodule')
    native, _ = capture_native(module, (0,))
    assert native == capture_python(module, (0,))
    assert list(native['state'].values()) == [4, 5, None]


def test_legacy_extended_expressions_remain_invalid(tmp_path):
    from amsforge.runtime.rust_core.lower import lower_eligible
    from amsforge_rust_runtime import Core
    module = project_module(tmp_path, 'module top; integer x; initial x=7/2; endmodule')
    data = json.loads(lower_eligible(module).payload)
    data['schema'] = '1.2'
    with pytest.raises(ValueError, match='instruction'):
        Core(json.dumps(data).encode())


def test_schema_111_retains_project_pending_reactivation(tmp_path):
    module = project_module(tmp_path, 'module top; integer a=0,n=0; initial begin a=1; #1 a=0; #0 a=1; end always @(posedge a) begin n=n+1; #2 n=n&255; end endmodule')
    assert module.schema_version == '1.11'
    native, _ = capture_native(module, (2,))
    assert native == capture_python(module, (2,))
    assert list(native['state'].values()) == [1, 2]
