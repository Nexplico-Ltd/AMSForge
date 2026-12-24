# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import json

from amsforge.cli import main
from amsforge.ir.codec import parse_ir_json
from amsforge.ir.model import IRContribution, IRIf
from amsforge.ir.validate import validate_ir


VALID_ANALOG = "module m; electrical a; analog begin V(a)<+1; end endmodule"
EVENT_SOURCE = "module m; initial begin end endmodule"
UNSUPPORTED_SOURCE = (
    "module m; electrical a; analog begin V(a)<+laplace_nd(V(a), {1}, {1}); end endmodule"
)
INVALID_SOURCE = "module m; electrical a; analog begin V(a)<+; end endmodule"


def _compile(source_path, output_path):
    return main(["compile", str(source_path), "--emit-ir", str(output_path)])


def _expressions(expr):
    yield expr
    for operand in expr.operands:
        yield from _expressions(operand)


def _statement_nodes(statements):
    for statement in statements:
        yield statement
        if isinstance(statement, IRContribution):
            yield from _expressions(statement.target)
            yield from _expressions(statement.value)
        else:
            yield from _expressions(statement.condition)
            yield from _statement_nodes(statement.then_statements)
            yield from _statement_nodes(statement.else_statements)


def _executable_nodes(module):
    for declaration in module.declarations:
        if declaration.initializer is not None:
            yield from _expressions(declaration.initializer)
    for process in module.analog_processes:
        yield process
        yield from _statement_nodes(process.statements)


def test_m12_acceptance_round_trip_and_rerun(tmp_path, capsys):
    source = tmp_path / "acceptance.vams"
    source_text = (
        "module m(a,b,out); input a,b; output out; electrical a,b,out; "
        "parameter real gain=2.0; "
        "analog begin if (V(a,b)>0) V(out)<+gain*V(a,b); "
        "else V(out)<+0; end "
        "analog begin I(out)<+1; end endmodule"
    )
    source.write_text(source_text, encoding="utf-8")
    first = tmp_path / "first.json"
    second = tmp_path / "second.json"

    assert _compile(source, first) == 0
    assert _compile(source, second) == 0
    captured = capsys.readouterr()

    assert captured.out == ""
    assert captured.err == ""
    assert first.read_bytes() == second.read_bytes()

    module = parse_ir_json(first.read_text(encoding="utf-8"))
    assert validate_ir(module) is None
    assert len(module.analog_processes) == 2
    gain = next(item for item in module.declarations if item.name == "gain")
    assert gain.kind == "parameter"
    assert gain.initializer.literal_value == 2.0

    first_process, second_process = module.analog_processes
    conditional = first_process.statements[0]
    assert isinstance(conditional, IRIf)
    voltage_probe = conditional.condition.operands[0]
    assert voltage_probe.kind == "probe_v"
    assert len(voltage_probe.operands) == 2
    assert conditional.then_statements[0].value.operator == "*"
    assert conditional.then_statements[0].value.operands[1].kind == "probe_v"
    assert len(conditional.then_statements[0].value.operands[1].operands) == 2
    assert conditional.else_statements[0].value.literal_value == 0
    assert second_process.statements[0].value.literal_value == 1

    nodes = list(_executable_nodes(module))
    ids = [node.id for node in nodes]
    assert len(ids) == len(set(ids))
    assert all(
        node.span.path == str(source)
        and 0 <= node.span.start.offset <= node.span.end.offset <= len(source_text)
        and node.span.start.line >= 1
        and node.span.start.column >= 1
        and node.span.end.line >= 1
        and node.span.end.column >= 1
        for node in nodes
    )


def test_m12_acceptance_rejects_event_process_with_source_location(
    tmp_path, capsys
):
    source = tmp_path / "acceptance-event.vams"
    output = tmp_path / "event.json"
    source.write_text(
        "module m(a,b,out); input a,b; output out; electrical a,b,out; "
        "parameter real gain=2.0; "
        "analog begin if (V(a,b)>0) V(out)<+gain*V(a,b); "
        "else V(out)<+0; end "
        "analog begin I(out)<+1; end "
        "initial begin gain=1; end endmodule",
        encoding="utf-8",
    )

    assert _compile(source, output) != 0
    captured = capsys.readouterr()

    assert captured.out == ""
    assert f"{source}:1:" in captured.err
    assert "event" in captured.err.lower() or "initial" in captured.err.lower()
    assert not output.exists()


def test_compile_emits_deterministic_newline_terminated_schema_1_ir(tmp_path, capsys):
    source = tmp_path / "m.vams"
    first = tmp_path / "first.ir.json"
    second = tmp_path / "second.ir.json"
    source.write_text(VALID_ANALOG, encoding="utf-8")

    assert _compile(source, first) == 0
    assert _compile(source, second) == 0
    captured = capsys.readouterr()

    assert captured.out == ""
    assert captured.err == ""
    assert first.read_bytes() == second.read_bytes()
    assert first.read_bytes().endswith(b"\n")
    assert json.loads(first.read_text(encoding="utf-8"))["schema_version"] == "1.1"


def test_compile_rejects_event_unsupported_and_invalid_sources(tmp_path, capsys):
    valid_event = "module m; integer x; initial begin x = 1; end endmodule"
    event_source = tmp_path / "event.vams"
    event_output = tmp_path / "event.ir.json"
    event_source.write_text(valid_event, encoding="utf-8")
    assert _compile(event_source, event_output) == 0
    assert json.loads(event_output.read_text(encoding="utf-8"))["schema_version"] == "1.2"
    captured = capsys.readouterr()
    assert captured.out == captured.err == ""

    for index, source_text in enumerate((UNSUPPORTED_SOURCE, INVALID_SOURCE)):
        source = tmp_path / f"bad-{index}.vams"
        output = tmp_path / f"bad-{index}.ir.json"
        source.write_text(source_text, encoding="utf-8")

        assert _compile(source, output) != 0
        captured = capsys.readouterr()
        assert captured.out == ""
        assert captured.err
        assert not output.exists()


def test_compile_preserves_existing_output_and_cleans_own_temp_on_failure(
    tmp_path, capsys
):
    source = tmp_path / "m.vams"
    output = tmp_path / "m.ir.json"
    original = b"existing output\n"
    source.write_text(EVENT_SOURCE, encoding="utf-8")
    output.write_bytes(original)

    assert _compile(source, output) != 0
    captured = capsys.readouterr()

    assert captured.out == ""
    assert captured.err
    assert output.read_bytes() == original
    assert list(tmp_path.glob(".m.ir.json.amsforge-*")) == []


def test_compile_rejects_cyclic_parameters_without_publishing_output(tmp_path, capsys):
    source = tmp_path / "cycle.vams"
    output = tmp_path / "cycle.ir.json"
    source.write_text("module m; parameter real gain=gain; endmodule", encoding="utf-8")
    original = b"preserve me\n"
    output.write_bytes(original)

    assert _compile(source, output) != 0
    captured = capsys.readouterr()
    assert captured.out == ""
    assert f"{source}:1:" in captured.err
    assert "parameter dependency cycle" in captured.err
    assert output.read_bytes() == original
    assert list(tmp_path.glob(".cycle.ir.json.amsforge-*")) == []


def test_bare_compile_is_rejected(capsys, tmp_path):
    source = tmp_path / "m.vams"
    source.write_text(VALID_ANALOG, encoding="utf-8")

    assert main(["compile", str(source)]) != 0
    captured = capsys.readouterr()

    assert captured.out == ""
    assert "--emit-ir" in captured.err


def test_compile_rejects_missing_source(tmp_path, capsys):
    output = tmp_path / "m.ir.json"

    assert _compile(tmp_path / "missing.vams", output) != 0
    captured = capsys.readouterr()

    assert captured.out == ""
    assert "unable to read source file" in captured.err
    assert not output.exists()


def test_compile_rejects_unreadable_source(tmp_path, capsys, monkeypatch):
    source = tmp_path / "m.vams"
    output = tmp_path / "m.ir.json"
    source.write_text(VALID_ANALOG, encoding="utf-8")

    def deny_read(_path):
        raise PermissionError("permission denied")

    monkeypatch.setattr("amsforge.cli.analyze_source", deny_read)

    assert _compile(source, output) != 0
    captured = capsys.readouterr()

    assert captured.out == ""
    assert "unable to read source file" in captured.err
    assert not output.exists()


def test_compile_rejects_invalid_output_parent(tmp_path, capsys):
    source = tmp_path / "m.vams"
    source.write_text(VALID_ANALOG, encoding="utf-8")
    output = tmp_path / "missing" / "m.ir.json"

    assert _compile(source, output) != 0
    captured = capsys.readouterr()

    assert captured.out == ""
    assert captured.err
    assert not output.exists()


def test_compile_rejects_unwritable_output_parent(tmp_path, capsys, monkeypatch):
    source = tmp_path / "m.vams"
    output_dir = tmp_path / "readonly"
    output = output_dir / "m.ir.json"
    source.write_text(VALID_ANALOG, encoding="utf-8")
    output_dir.mkdir()

    def deny_tempfile(*args, **kwargs):
        raise PermissionError("permission denied")

    monkeypatch.setattr("amsforge.cli.tempfile.NamedTemporaryFile", deny_tempfile)

    assert _compile(source, output) != 0
    captured = capsys.readouterr()

    assert captured.out == ""
    assert "unable to write IR output" in captured.err
    assert not output.exists()
    assert list(output_dir.glob(".m.ir.json.amsforge-*")) == []


def test_compile_rejects_directory_as_output_without_disturbing_it(tmp_path, capsys):
    source = tmp_path / "m.vams"
    output = tmp_path / "destination"
    source.write_text(VALID_ANALOG, encoding="utf-8")
    output.mkdir()

    assert _compile(source, output) != 0
    captured = capsys.readouterr()

    assert captured.out == ""
    assert captured.err
    assert output.is_dir()
    assert list(tmp_path.glob(".destination.amsforge-*")) == []
