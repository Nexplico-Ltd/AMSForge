# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from pathlib import Path
import hashlib
import json
import subprocess

import pytest

from amsforge.backends.ngspice import simulate
from amsforge.backends.ngspice.simulate import SimulationError, run_simulation


VALID_ANALOG = (
    "module m(a); output a; electrical a; analog begin V(a)<+1; end endmodule"
)
VALID_DECK = (
    ".model af_instance af_model\n"
    "Vstim af_port0 0 1\n"
    "N1 af_port0 af_instance\n"
    ".control\npre_osdi model.osdi\ntran 1n 2n\n.endc\n.end\n"
)


def _inputs(tmp_path: Path) -> tuple[Path, Path, Path]:
    source, deck, output = tmp_path / "m.vams", tmp_path / "testbench.cir", tmp_path / "result"
    source.write_text(VALID_ANALOG, encoding="utf-8")
    deck.write_text(VALID_DECK, encoding="utf-8")
    return source, deck, output


def _success(args, *, cwd, text, capture_output, check):
    if args[-1] == "--version":
        version = "openvaf 23.5.0\n" if args[0] == "openvaf" else "ngspice-44.2\n"
        return subprocess.CompletedProcess(args, 0, version, "")
    if args[0] == "openvaf":
        (Path(cwd) / "model.osdi").write_bytes(b"osdi")
        return subprocess.CompletedProcess(args, 0, "built\n", "")
    return subprocess.CompletedProcess(args, 0, "No. of Data Rows : 2\n", "")


def _assert_clean_failure(tmp_path: Path, output: Path) -> None:
    assert not output.exists()
    assert list(tmp_path.glob(".result.amsforge-*")) == []


def test_simulate_publishes_only_after_analysis(tmp_path, monkeypatch):
    source, deck, output = _inputs(tmp_path)
    calls = []

    def fake_run(args, *, cwd, text, capture_output, check):
        calls.append((args, Path(cwd), text, capture_output, check))
        assert not output.exists()
        if args[-1] == "--version":
            version = "openvaf 23.5.0\n" if args[0] == "openvaf" else "ngspice-44.2\n"
            return subprocess.CompletedProcess(args, 0, version, "")
        if args[0] == "ngspice":
            supplied_deck = (Path(cwd) / "testbench.cir").read_text(encoding="utf-8")
            assert "pre_osdi model.osdi" in supplied_deck
            assert ".model af_instance af_model" in supplied_deck
            assert "N1 af_port0 af_instance" in supplied_deck
            assert (Path(cwd) / "model.osdi").read_bytes() == b"osdi"
        return _success(args, cwd=cwd, text=text, capture_output=capture_output, check=check)

    monkeypatch.setattr(simulate.subprocess, "run", fake_run)
    run_simulation(source, deck, output)

    assert [call[0] for call in calls] == [
        ["openvaf", "--version"],
        ["ngspice", "--version"],
        ["openvaf", "model.va"],
        ["ngspice", "-b", "testbench.cir"],
    ]
    assert calls[2][1] == calls[3][1]
    assert all(call[2:] == (True, True, False) for call in calls)
    assert (output / "model.osdi").read_bytes() == b"osdi"
    assert (output / "testbench.cir").read_bytes() == deck.read_bytes()
    assert (output / "openvaf.stdout").read_text() == "built\n"
    assert (output / "ngspice.stdout").read_text() == "No. of Data Rows : 2\n"
    assert {item.name for item in output.iterdir()} == {
        "model.va", "model.cir", "model.osdi", "testbench.cir",
        "openvaf.stdout", "openvaf.stderr", "ngspice.stdout", "ngspice.stderr",
        "manifest.json",
    }
    manifest = (output / "manifest.json").read_text(encoding="utf-8")
    assert manifest.endswith("\n")
    assert '"openvaf": "openvaf 23.5.0"' in manifest
    assert '"ngspice": "ngspice-44.2"' in manifest
    assert list(tmp_path.glob(".result.amsforge-*")) == []


def test_simulate_records_failed_version_probes_without_inventing_versions(
    tmp_path, monkeypatch
):
    source, deck, output = _inputs(tmp_path)

    def probe_failure_then_successful_run(args, *, cwd, text, capture_output, check):
        if args[-1] == "--version":
            return subprocess.CompletedProcess(args, 1, "", "probe unavailable")
        return _success(
            args, cwd=cwd, text=text, capture_output=capture_output, check=check
        )

    monkeypatch.setattr(simulate.subprocess, "run", probe_failure_then_successful_run)
    run_simulation(source, deck, output)

    manifest = (output / "manifest.json").read_text(encoding="utf-8")
    assert '"openvaf": "unavailable: version probe failed (exit 1)"' in manifest
    assert '"ngspice": "unavailable: version probe failed (exit 1)"' in manifest


def test_simulate_compiles_the_captured_source_bytes(tmp_path, monkeypatch):
    source, deck, output = _inputs(tmp_path)
    original_bytes = source.read_bytes()
    original_text = original_bytes.decode("utf-8")
    rendered_texts = []
    render_source_text = simulate.render_backend_source_text
    expected_veriloga, _ = render_source_text(original_text, source)

    def replace_source_before_render(source_text, source_path):
        rendered_texts.append((source_text, source_path))
        source.write_text(
            "module changed(a); output a; electrical a; analog begin V(a)<+2; end endmodule",
            encoding="utf-8",
        )
        return render_source_text(source_text, source_path)

    monkeypatch.setattr(simulate, "render_backend_source_text", replace_source_before_render)
    monkeypatch.setattr(simulate.subprocess, "run", _success)

    run_simulation(source, deck, output)

    assert rendered_texts == [(original_text, source)]
    rendered_veriloga = (output / "model.va").read_text(encoding="utf-8")
    assert rendered_veriloga == expected_veriloga
    manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["source_sha256"] == hashlib.sha256(original_bytes).hexdigest()


def test_simulate_rejects_unrelated_deck_before_ngspice(tmp_path, monkeypatch):
    source, deck, output = _inputs(tmp_path)
    deck.write_text("V1 in 0 1\n.control\ntran 1n 2n\n.endc\n.end\n", encoding="utf-8")
    calls = []
    monkeypatch.setattr(
        simulate.subprocess,
        "run",
        lambda args, **kwargs: calls.append(args) or _success(args, **kwargs),
    )

    with pytest.raises(SimulationError) as exc:
        run_simulation(source, deck, output)

    assert exc.value.stage == "output"
    assert "model.osdi" in exc.value.detail
    assert "af_model" in exc.value.detail
    assert "N1" in exc.value.detail
    assert calls == []
    _assert_clean_failure(tmp_path, output)


def test_simulate_ignores_bindings_after_first_end(tmp_path, monkeypatch):
    source, deck, output = _inputs(tmp_path)
    deck.write_text(
        "V1 in 0 1\n.control\ntran 1n 2n\n.endc\n.END\n"
        ".model af_instance af_model\nN1 af_port0 af_instance\n"
        ".control\npre_osdi model.osdi\n.endc\n",
        encoding="utf-8",
    )
    calls = []
    monkeypatch.setattr(
        simulate.subprocess,
        "run",
        lambda args, **kwargs: calls.append(args) or _success(args, **kwargs),
    )

    with pytest.raises(SimulationError) as exc:
        run_simulation(source, deck, output)

    assert exc.value.stage == "output"
    assert "pre_osdi model.osdi" in exc.value.detail
    assert calls == []
    _assert_clean_failure(tmp_path, output)


@pytest.mark.parametrize("destination_kind", ["directory", "symlink"])
def test_simulate_rejects_existing_destination_unchanged(tmp_path, monkeypatch, destination_kind):
    source, deck, output = _inputs(tmp_path)
    if destination_kind == "directory":
        output.mkdir()
        sentinel = output / "keep"
        sentinel.write_bytes(b"original")
    else:
        target = tmp_path / "target"
        target.mkdir()
        sentinel = target / "keep"
        sentinel.write_bytes(b"original")
        output.symlink_to(target, target_is_directory=True)
    monkeypatch.setattr(simulate.subprocess, "run", _success)

    with pytest.raises(SimulationError, match="destination already exists"):
        run_simulation(source, deck, output)

    assert sentinel.read_bytes() == b"original"
    assert list(tmp_path.glob(".result.amsforge-*")) == []


def test_simulate_rejects_missing_parent(tmp_path):
    source, deck, _ = _inputs(tmp_path)
    output = tmp_path / "missing" / "result"
    with pytest.raises(SimulationError, match="output parent does not exist"):
        run_simulation(source, deck, output)


def test_simulate_rejects_missing_testbench(tmp_path):
    source, _, output = _inputs(tmp_path)
    with pytest.raises(SimulationError) as exc:
        run_simulation(source, tmp_path / "missing.cir", output)
    assert exc.value.stage == "testbench"
    _assert_clean_failure(tmp_path, output)


def test_simulate_wraps_unreadable_testbench(tmp_path, monkeypatch):
    source, deck, output = _inputs(tmp_path)
    original = Path.read_bytes

    def fail_deck(path):
        if path == deck:
            raise OSError("permission denied")
        return original(path)

    monkeypatch.setattr(Path, "read_bytes", fail_deck)
    with pytest.raises(SimulationError) as exc:
        run_simulation(source, deck, output)
    assert exc.value.stage == "testbench"
    assert exc.value.detail == "permission denied"
    _assert_clean_failure(tmp_path, output)


@pytest.mark.parametrize(
    ("failure_stage", "failure_kind", "expected_detail"),
    [
        ("openvaf", "missing", "not found"),
        ("ngspice", "missing", "not found"),
        ("openvaf", "nonzero", "compiler rejected model"),
        ("ngspice", "nonzero", "analysis failed"),
        ("openvaf", "missing_osdi", "model.osdi is missing or empty"),
        ("openvaf", "empty_osdi", "model.osdi is missing or empty"),
        ("ngspice", "no_rows", "no completed analysis rows"),
    ],
)
def test_simulate_failures_cleanup_only_private_staging(
    tmp_path, monkeypatch, failure_stage, failure_kind, expected_detail
):
    source, deck, output = _inputs(tmp_path)

    def fail_run(args, *, cwd, text, capture_output, check):
        if args[-1] == "--version":
            version = "openvaf 23.5.0\n" if args[0] == "openvaf" else "ngspice-44.2\n"
            return subprocess.CompletedProcess(args, 0, version, "")
        stage = args[0]
        if failure_kind == "missing" and stage == failure_stage:
            raise FileNotFoundError(f"{stage} not found")
        if stage == "openvaf":
            if failure_kind != "missing_osdi":
                (Path(cwd) / "model.osdi").write_bytes(b"osdi")
            if failure_kind == "empty_osdi":
                (Path(cwd) / "model.osdi").write_bytes(b"")
            if failure_kind == "nonzero" and failure_stage == "openvaf":
                return subprocess.CompletedProcess(args, 1, "", "compiler rejected model")
            return subprocess.CompletedProcess(args, 0, "built\n", "")
        if failure_kind == "nonzero" and failure_stage == "ngspice":
            return subprocess.CompletedProcess(args, 1, "", "analysis failed")
        return subprocess.CompletedProcess(args, 0, "No. of Data Rows : 0\n", "")

    monkeypatch.setattr(simulate.subprocess, "run", fail_run)
    with pytest.raises(SimulationError) as exc:
        run_simulation(source, deck, output)
    assert exc.value.stage == failure_stage
    assert expected_detail in exc.value.detail
    _assert_clean_failure(tmp_path, output)


def test_simulate_preserves_original_compile_error(tmp_path, monkeypatch):
    from amsforge.backends.ngspice.lower import BackendLoweringError
    from amsforge.frontend.analyzer import analyze_source
    from amsforge.ir.build import build_analog_ir

    source, deck, output = _inputs(tmp_path)
    span = build_analog_ir(analyze_source(source)).span

    def reject(_source_text, _source_path):
        raise BackendLoweringError("unsupported backend lowering", span)

    monkeypatch.setattr(simulate, "render_backend_source_text", reject)
    with pytest.raises(BackendLoweringError, match="unsupported backend lowering"):
        run_simulation(source, deck, output)
    _assert_clean_failure(tmp_path, output)


def test_simulate_preserves_racing_destination_on_publication_failure(
    tmp_path, monkeypatch
):
    source, deck, output = _inputs(tmp_path)
    publish = simulate._publish_new_directory

    def race_create_destination(staging: Path, destination: Path) -> None:
        destination.mkdir()
        (destination / "owner.bin").write_bytes(b"created concurrently")
        publish(staging, destination)

    monkeypatch.setattr(simulate, "_publish_new_directory", race_create_destination)
    monkeypatch.setattr(simulate.subprocess, "run", _success)

    with pytest.raises(SimulationError) as exc:
        run_simulation(source, deck, output)

    assert exc.value.stage == "output"
    assert (output / "owner.bin").read_bytes() == b"created concurrently"
    assert {item.name for item in output.iterdir()} == {"owner.bin"}
    assert list(tmp_path.glob(".result.amsforge-*")) == []


def test_standard_headers_preserve_original_simulation_hash(tmp_path, monkeypatch):
    source, deck, output = _inputs(tmp_path)
    original = '`include "disciplines.vams"\n`include "constants.vams"\n' + VALID_ANALOG
    source.write_text(original, encoding='utf-8')
    monkeypatch.setattr(simulate.subprocess, 'run', _success)
    run_simulation(source, deck, output)
    manifest = json.loads((output / 'manifest.json').read_text())
    assert manifest['source_sha256'] == hashlib.sha256(original.encode()).hexdigest()


def _fault_run(failure):
    def run(args, *, cwd, text, capture_output, check):
        if args[-1] == "--version":
            version = "openvaf 23.5.0\n" if args[0] == "openvaf" else "ngspice-44.2\n"
            return subprocess.CompletedProcess(args, 0, version, "")
        if failure == "missing" and args[0] == "ngspice":
            raise FileNotFoundError("ngspice not found")
        if args[0] == "openvaf":
            if failure == "openvaf_nonzero":
                return subprocess.CompletedProcess(args, 1, "ov out", "compiler rejected model")
            if failure != "missing_osdi":
                (Path(cwd) / "model.osdi").write_bytes(b"osdi")
            return subprocess.CompletedProcess(args, 0, "built\n", "ov warn")
        if failure == "ngspice_nonzero":
            return subprocess.CompletedProcess(args, 1, "sp out", "analysis failed")
        return subprocess.CompletedProcess(args, 0, "No. of Data Rows : 0\n", "sp err")
    return run


def _raise_simulation(tmp_path, monkeypatch, failure):
    source, deck, output = _inputs(tmp_path)
    monkeypatch.setattr(simulate.subprocess, "run", _fault_run(failure))
    with pytest.raises(SimulationError) as exc:
        run_simulation(source, deck, output)
    return exc.value


def test_openvaf_failure_carries_streams_and_is_a_model_fault(tmp_path, monkeypatch):
    error = _raise_simulation(tmp_path, monkeypatch, "openvaf_nonzero")
    assert (error.stdout, error.stderr, error.model_fault) == ("ov out", "compiler rejected model", True)
    assert str(error) == error.detail


def test_ngspice_failure_carries_streams_and_is_a_model_fault(tmp_path, monkeypatch):
    error = _raise_simulation(tmp_path, monkeypatch, "ngspice_nonzero")
    assert (error.stdout, error.stderr, error.model_fault) == ("sp out", "analysis failed", True)


def test_no_completed_rows_carries_streams_and_is_a_model_fault(tmp_path, monkeypatch):
    error = _raise_simulation(tmp_path, monkeypatch, "no_rows")
    assert "No. of Data Rows : 0" in error.stdout and error.stderr == "sp err" and error.model_fault is True


def test_missing_osdi_carries_openvaf_streams_and_is_a_model_fault(tmp_path, monkeypatch):
    error = _raise_simulation(tmp_path, monkeypatch, "missing_osdi")
    assert error.stage == "openvaf" and error.stderr == "ov warn" and error.model_fault is True


def test_missing_tool_is_an_environment_fault_without_streams(tmp_path, monkeypatch):
    error = _raise_simulation(tmp_path, monkeypatch, "missing")
    assert (error.stage, error.stdout, error.stderr, error.model_fault) == ("ngspice", "", "", False)


def test_deck_faults_are_model_faults_at_stage_output(tmp_path, monkeypatch):
    source, deck, output = _inputs(tmp_path)
    monkeypatch.setattr(simulate.subprocess, "run", _success)
    deck.write_bytes(b"\xff\xfe")
    with pytest.raises(SimulationError) as invalid_utf8:
        run_simulation(source, deck, output)
    deck.write_text("V1 in 0 1\n.end\n", encoding="utf-8")
    with pytest.raises(SimulationError) as unbound:
        run_simulation(source, deck, output)
    for error in (invalid_utf8.value, unbound.value):
        assert error.stage == "output" and error.model_fault is True


def test_source_not_utf8_is_a_model_fault(tmp_path, monkeypatch):
    source, deck, output = _inputs(tmp_path)
    source.write_bytes(b"\xff\xfe")
    with pytest.raises(SimulationError) as exc:
        run_simulation(source, deck, output)
    assert exc.value.stage == "source" and exc.value.model_fault is True


def test_environment_faults_are_not_model_faults(tmp_path):
    source, deck, output = _inputs(tmp_path)
    cases = [
        (source.with_name("nope.vams"), deck, output, "source"),
        (source, deck.with_name("nope.cir"), output, "testbench"),
        (source, deck, tmp_path / "no" / "result", "output"),
    ]
    for case_source, case_deck, case_output, stage in cases:
        with pytest.raises(SimulationError) as exc:
            run_simulation(case_source, case_deck, case_output)
        assert exc.value.stage == stage and exc.value.model_fault is False
    output.mkdir()
    with pytest.raises(SimulationError) as exists:
        run_simulation(source, deck, output)
    assert exists.value.stage == "output" and exists.value.model_fault is False
