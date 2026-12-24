# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import json
from pathlib import Path

from amsforge.cli import main


VALID_ANALOG = "module m; electrical a; analog begin V(a)<+1; end endmodule"
SIMULATABLE_ANALOG = (
    "module m(a); output a; electrical a; analog begin V(a)<+1; end endmodule"
)
SIMULATION_DECK = (
    ".model af_instance af_model\n"
    "Vstim af_port0 0 1\n"
    "N1 af_port0 af_instance\n"
    ".control\npre_osdi model.osdi\ntran 1n 2n\n.endc\n.end\n"
)
EVENT_SOURCE = "module m; initial begin end endmodule"


def _compile(source: Path, output_dir: Path) -> int:
    return main(
        [
            "compile",
            str(source),
            "--backend",
            "ngspice",
            "--output-dir",
            str(output_dir),
        ]
    )


def test_backend_output_is_deterministic_and_silent(tmp_path, capsys):
    source = tmp_path / "m.vams"
    first, second = tmp_path / "first", tmp_path / "second"
    source.write_text(VALID_ANALOG, encoding="utf-8")

    assert _compile(source, first) == 0
    assert _compile(source, second) == 0
    captured = capsys.readouterr()

    assert {path.name for path in first.iterdir()} == {"model.va", "model.cir"}
    assert (first / "model.va").read_bytes() == (second / "model.va").read_bytes()
    assert (first / "model.cir").read_bytes() == (second / "model.cir").read_bytes()
    assert captured.out == ""
    assert captured.err == ""


def test_simulate_requires_testbench_and_output_dir(tmp_path, capsys, monkeypatch):
    source = tmp_path / "m.vams"
    deck = tmp_path / "testbench.cir"
    output = tmp_path / "simulation"
    source.write_text(SIMULATABLE_ANALOG, encoding="utf-8")
    deck.write_text(SIMULATION_DECK, encoding="utf-8")

    def unavailable(*_args, **_kwargs):
        raise FileNotFoundError("openvaf not found")

    monkeypatch.setattr("amsforge.backends.ngspice.simulate.subprocess.run", unavailable)
    assert (
        main(
            [
                "simulate",
                str(source),
                "--testbench",
                str(deck),
                "--output-dir",
                str(output),
            ]
        )
        == 1
    )
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "amsforge simulate: openvaf: openvaf not found\n"

    assert main(["simulate", str(source), "--output-dir", str(output)]) == 2
    assert "--testbench is required" in capsys.readouterr().err

    assert main(["simulate", str(source), "--testbench", str(deck)]) == 2
    assert "--output-dir" in capsys.readouterr().err


def test_simulate_cli_runs_and_publishes_results(tmp_path, capsys, monkeypatch):
    import subprocess
    from pathlib import Path

    source, deck, output = tmp_path / "m.vams", tmp_path / "testbench.cir", tmp_path / "result"
    source.write_text(SIMULATABLE_ANALOG, encoding="utf-8")
    deck.write_text(SIMULATION_DECK, encoding="utf-8")

    def fake_run(args, *, cwd, text, capture_output, check):
        if args[0] == "openvaf":
            (Path(cwd) / "model.osdi").write_bytes(b"osdi")
            return subprocess.CompletedProcess(args, 0, "compiled\n", "")
        return subprocess.CompletedProcess(args, 0, "No. of Data Rows : 1\n", "")

    monkeypatch.setattr("amsforge.backends.ngspice.simulate.subprocess.run", fake_run)
    assert main([
        "simulate", str(source), "--testbench", str(deck), "--output-dir", str(output)
    ]) == 0
    captured = capsys.readouterr()
    assert captured.out == captured.err == ""
    assert (output / "model.osdi").read_bytes() == b"osdi"
    assert (output / "ngspice.stdout").read_text() == "No. of Data Rows : 1\n"


def test_simulate_cli_preserves_source_mapped_compile_diagnostic(
    tmp_path, capsys, monkeypatch
):
    from amsforge.backends.ngspice.lower import BackendLoweringError
    from amsforge.frontend.analyzer import analyze_source
    from amsforge.ir.build import build_analog_ir

    source, deck, output = tmp_path / "m.vams", tmp_path / "testbench.cir", tmp_path / "result"
    source.write_text(VALID_ANALOG, encoding="utf-8")
    deck.write_text(".end\n", encoding="utf-8")
    span = build_analog_ir(analyze_source(source)).span

    def reject(_source_text, _source_path):
        raise BackendLoweringError("simulated lowering rejection", span)

    monkeypatch.setattr(
        "amsforge.backends.ngspice.simulate.render_backend_source_text", reject
    )
    assert main([
        "simulate", str(source), "--testbench", str(deck), "--output-dir", str(output)
    ]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert f"{source}:1:" in captured.err
    assert "error: AF6001: simulated lowering rejection" in captured.err
    assert not output.exists()


def test_m13_acceptance_combined_constructs(tmp_path, capsys):
    source = tmp_path / "combined.vams"
    source.write_text(
        "module m(a,out); input a; output out; electrical a,out; "
        "parameter real gain=2.0; analog begin "
        "if (V(a)>0) if (V(a)<1) V(out)<+transition(gain,0,1); "
        "else I(out)<+I(a); else V(out)<+0; end endmodule",
        encoding="utf-8",
    )
    first, second = tmp_path / "first", tmp_path / "second"

    assert _compile(source, first) == 0
    assert _compile(source, second) == 0
    assert (first / "model.va").read_bytes() == (second / "model.va").read_bytes()
    assert (first / "model.cir").read_bytes() == (second / "model.cir").read_bytes()
    veriloga = (first / "model.va").read_text(encoding="utf-8")
    expected_nested_if = (
        "  if ((V(af_d0) > 0)) begin\n"
        "    if ((V(af_d0) < 1)) begin\n"
        "      V(af_d1) <+ transition(af_d2, 0, 1);\n"
        "    end\n"
        "    else begin\n"
        "      I(af_d1) <+ I(af_d0);\n"
        "    end\n"
        "  end\n"
        "  else begin\n"
        "    V(af_d1) <+ 0;\n"
        "  end"
    )
    assert expected_nested_if in veriloga
    assert "pre_osdi model.osdi" in (first / "model.cir").read_text(encoding="utf-8")
    assert ".tran" not in (first / "model.cir").read_text(encoding="utf-8")

    ir_path = tmp_path / "combined.ir.json"
    assert main(["compile", str(source), "--emit-ir", str(ir_path)]) == 0
    assert json.loads(ir_path.read_text(encoding="utf-8"))["schema_version"] == "1.1"

    event_source, event_output = tmp_path / "event.vams", tmp_path / "event"
    event_source.write_text(EVENT_SOURCE, encoding="utf-8")
    assert _compile(event_source, event_output) != 0
    captured = capsys.readouterr()
    assert captured.out == ""
    assert f"{event_source}:1:" in captured.err
    assert not event_output.exists()


def test_backend_mode_preserves_ir_mode_and_modes_are_exclusive(tmp_path, capsys):
    source = tmp_path / "m.vams"
    ir = tmp_path / "m.ir.json"
    source.write_text(VALID_ANALOG, encoding="utf-8")

    assert main(["compile", str(source), "--emit-ir", str(ir)]) == 0
    captured = capsys.readouterr()
    assert ir.is_file()
    assert captured.out == captured.err == ""

    assert (
        main(
            [
                "compile",
                str(source),
                "--emit-ir",
                str(tmp_path / "both.json"),
                "--backend",
                "ngspice",
                "--output-dir",
                str(tmp_path / "both"),
            ]
        )
        != 0
    )
    assert capsys.readouterr().out == ""


def test_backend_rejects_missing_source_without_publication(tmp_path, capsys):
    output = tmp_path / "out"

    assert _compile(tmp_path / "missing.vams", output) != 0
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "unable to read source file" in captured.err
    assert not output.exists()
    assert list(tmp_path.glob(".out.amsforge-*")) == []


def test_backend_rejects_event_source_with_source_location(tmp_path, capsys):
    source, output = tmp_path / "event.vams", tmp_path / "out"
    source.write_text(EVENT_SOURCE, encoding="utf-8")

    assert _compile(source, output) != 0
    captured = capsys.readouterr()
    assert captured.out == ""
    assert f"{source}:1:" in captured.err
    assert not output.exists()
    assert list(tmp_path.glob(".out.amsforge-*")) == []


def test_backend_preserves_existing_destination(tmp_path, capsys):
    source, output = tmp_path / "m.vams", tmp_path / "out"
    source.write_text(VALID_ANALOG, encoding="utf-8")
    output.mkdir()
    sentinel = output / "keep.txt"
    sentinel.write_bytes(b"user data\n")

    assert _compile(source, output) != 0
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err
    assert sentinel.read_bytes() == b"user data\n"
    assert {item.name for item in output.iterdir()} == {"keep.txt"}
    assert list(tmp_path.glob(".out.amsforge-*")) == []


def test_backend_rejects_missing_destination_parent(tmp_path, capsys):
    source, output = tmp_path / "m.vams", tmp_path / "missing" / "out"
    source.write_text(VALID_ANALOG, encoding="utf-8")

    assert _compile(source, output) != 0
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err
    assert not output.parent.exists()


def test_backend_rejects_destination_named_model_va_directory(tmp_path, capsys):
    source = tmp_path / "m.vams"
    output = tmp_path / "model.va"
    source.write_text(VALID_ANALOG, encoding="utf-8")
    output.mkdir()
    sentinel = output / "keep"
    sentinel.write_bytes(b"preserve\n")

    assert _compile(source, output) != 0
    assert sentinel.read_bytes() == b"preserve\n"
    assert list(tmp_path.glob(".model.va.amsforge-*")) == []
    assert capsys.readouterr().out == ""


def test_second_artifact_write_failure_publishes_neither_file(
    tmp_path, capsys, monkeypatch
):
    source, output = tmp_path / "m.vams", tmp_path / "out"
    source.write_text(VALID_ANALOG, encoding="utf-8")
    original_write_text = Path.write_text

    def fail_netlist(path, *args, **kwargs):
        if path.name == "model.cir":
            raise OSError("simulated second artifact write failure")
        return original_write_text(path, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", fail_netlist)
    assert _compile(source, output) != 0
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err
    assert not output.exists()
    assert list(tmp_path.glob(".out.amsforge-*")) == []


def test_destination_created_before_promotion_is_preserved(
    tmp_path, capsys, monkeypatch
):
    source, output = tmp_path / "m.vams", tmp_path / "out"
    source.write_text(VALID_ANALOG, encoding="utf-8")
    from amsforge.backends.ngspice import publish

    promote = publish._publish_new_directory

    def race_create_destination(staging: Path, destination: Path) -> None:
        destination.mkdir()
        (destination / "owner.txt").write_bytes(b"created concurrently\n")
        promote(staging, destination)

    monkeypatch.setattr(publish, "_publish_new_directory", race_create_destination)
    assert _compile(source, output) != 0
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err
    assert {item.name for item in output.iterdir()} == {"owner.txt"}
    assert (output / "owner.txt").read_bytes() == b"created concurrently\n"
    assert list(tmp_path.glob(".out.amsforge-*")) == []


def test_cli_reports_source_mapped_backend_diagnostic(tmp_path, capsys, monkeypatch):
    from amsforge.backends.ngspice.lower import BackendLoweringError
    from amsforge.frontend.analyzer import analyze_source
    from amsforge.ir.build import build_analog_ir

    source, output = tmp_path / "input.vams", tmp_path / "out"
    source.write_text(
        VALID_ANALOG, encoding="utf-8"
    )
    span = build_analog_ir(analyze_source(source)).span

    def reject_backend(_source):
        raise BackendLoweringError("backend-specific failure", span)

    monkeypatch.setattr("amsforge.cli.render_backend_source", reject_backend)

    assert _compile(source, output) != 0
    captured = capsys.readouterr()
    assert captured.out == ""
    assert f"{source}:1:" in captured.err
    assert "error: AF6001: backend-specific failure" in captured.err
    assert not output.exists()
