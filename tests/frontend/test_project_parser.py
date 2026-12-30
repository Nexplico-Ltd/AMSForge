# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import pytest

from amsforge.frontend.project_parser import parse_compilation_unit
from amsforge.frontend.parser import parse_text
from amsforge.frontend.analyzer import analyze_text
from amsforge.frontend.syntax import SyntaxBinary, SyntaxReference
from amsforge.frontend.diagnostics import SupportStatus


def test_multiple_modules_and_named_instance_spans():
    source = ('// unicode: \u03a9\r\n`include "disciplines.vams"\r\n'
              'module child(a); input integer a; endmodule\r\n'
              'module top; integer drive; parameter integer k=2;\r\n'
              'child #(.gain(k+1)) u(.a(drive)); endmodule\r\n')
    result = parse_compilation_unit(source, "project.vams")
    assert result.diagnostics == ()
    assert [m.name for m in result.modules] == ["child", "top"]
    instance = result.modules[1].instances[0]
    assert instance.module_name == "child"
    assert instance.name == "u"
    assert instance.overrides[0].name == "gain"
    assert isinstance(instance.overrides[0].value, SyntaxBinary)
    assert instance.connections[0].name == "a"
    assert isinstance(instance.connections[0].value, SyntaxReference)
    for value, spelling in [(instance, 'child #(.gain(k+1)) u(.a(drive));'),
                            (instance.overrides[0], '.gain(k+1)'),
                            (instance.connections[0], '.a(drive)')]:
        assert value.span.path == "project.vams"
        assert source[value.span.start.offset:value.span.end.offset] == spelling
        assert value.span.start.line == 5
    assert parse_text(source, "project.vams").module is None


def test_empty_override_and_connection_lists():
    result = parse_compilation_unit('module top; child #() u(); endmodule', "empty.vams")
    assert result.diagnostics == ()
    assert result.modules[0].instances[0].overrides == ()
    assert result.modules[0].instances[0].connections == ()


@pytest.mark.parametrize("body", [
    'child u(a, .b(c));', 'child u(a,,b);', 'child #(2) u();', 'child u[2:0]();',
    'generate child u(); endgenerate',
])
def test_unsupported_instance_forms_fail_explicitly(body):
    result = parse_compilation_unit(f'module top; {body} endmodule', "bad.vams")
    assert result.modules == ()
    assert result.diagnostics[0].span.path == "bad.vams"


def test_legacy_analyzer_does_not_silently_drop_instances():
    result = analyze_text('module top; child u(); endmodule', "legacy.vams")
    assert any(d.support_status is SupportStatus.UNSUPPORTED for d in result.diagnostics)


@pytest.mark.parametrize("expression, operator", [("k+1", "+"), ("k-1", "-")])
def test_compact_arithmetic_retains_binary_operator(expression, operator):
    result = parse_text(f"module m; integer k; initial k={expression}; endmodule", "compact.vams")
    assert result.diagnostics == ()
    value = result.module.processes[0].statements[0].value
    assert isinstance(value, SyntaxBinary)
    assert value.operator == operator
    assert value.right.value == 1
