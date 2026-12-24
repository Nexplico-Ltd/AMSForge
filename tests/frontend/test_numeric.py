# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import pytest
from amsforge.frontend.parser import parse_text
from amsforge.frontend.analyzer import analyze_text
from amsforge.ir import build_analog_ir


@pytest.mark.parametrize('text,expected', [('25.0K',25000.0),('250.0p',2.5e-10),('1K',1000.0),('0p',0.0),('.5p',5e-13)])
def test_suffix_value_type_and_original_span(text, expected):
    source = f'module m; parameter real c={text}; endmodule'
    parsed = parse_text(source, 'numeric.vams')
    assert not parsed.diagnostics
    literal = parsed.module.declarations[0].declarators[0].initializer
    assert type(literal.value) is float
    assert literal.value == expected
    assert source[literal.span.start.offset:literal.span.end.offset] == text


def test_negative_suffix_remains_unary_and_builds_real_ir():
    result = analyze_text('module m; parameter real r=-25.0K; endmodule', 'numeric.vams')
    assert not result.diagnostics
    value = build_analog_ir(result).declarations[0].initializer
    assert value.operator == '-'
    assert value.operands[0].literal_value == 25000.0


@pytest.mark.parametrize('token', ['25e3K','1KK','1u','1'+'0'*400+'K','0.'+'0'*400+'1p'])
def test_bad_or_out_of_range_scaled_numbers_return_diagnostics(token):
    parsed = parse_text(f'module m; parameter real x={token}; endmodule', 'bad-number.vams')
    assert parsed.module is None
    assert parsed.diagnostics
    assert parsed.diagnostics[0].span.path == 'bad-number.vams'


def test_scaled_delay_does_not_become_integer_ticks(tmp_path):
    from amsforge.cli import main
    path=tmp_path/'scaled.vams'
    path.write_text('module m; integer x; initial begin #1K x=1; end endmodule')
    output=tmp_path/'result'
    assert main(['simulate',str(path),'--output-dir',str(output)]) != 0
    assert not output.exists()


def test_scaled_literal_does_not_initialize_integer_parameter():
    result=analyze_text('module m; parameter integer n=1K; integer x; initial begin x=n; end endmodule','integer.vams')
    from amsforge.ir.build_event import build_event_ir
    from amsforge.ir.build import IRBuildError
    with pytest.raises(IRBuildError):
        build_event_ir(result)
