# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Per-command envelope producers.

Each producer calls the same library functions as the text command path and returns
``(envelope, exit_code)``, where the exit code is the number the text path returns.
"""
import json
import os
from pathlib import Path
import tempfile

from amsforge.backends.ngspice.compile import render_backend_source
from amsforge.backends.ngspice.lower import BackendLoweringError
from amsforge.backends.ngspice.publish import publish_backend_artifacts
from amsforge.backends.ngspice.simulate import SimulationError, run_simulation
from amsforge.frontend.analyzer import analyze_source, analyze_text
from amsforge.frontend.report import build_report, render_json
from amsforge.frontend.semantic import Domain
from amsforge.ir import build_event_ir
from amsforge.ir.build import IRBuildError, build_analog_ir
from amsforge.ir.codec import render_ir_json
from amsforge.ir.validate import IRValidationError
from amsforge.spec_check.commands import _check_output_destination, evaluate_check, write_result
from amsforge.spec_check.errors import CheckError

from .envelope import artifact, build_envelope, diagnostic, log_entry


def analyze_envelope(source: str) -> tuple[dict, int]:
    path = Path(source)
    try:
        path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        status = "failed" if isinstance(exc, UnicodeError) else "error"
        return build_envelope(
            command="analyze", stage="analyze", status=status, exit_code=1,
            diagnostics=[diagnostic("AF7001", f"unable to read source file '{source}': {exc}", origin="tool")],
        ), 1
    report = build_report(analyze_source(path), source)
    diagnostics = [
        diagnostic(item.code, item.message, origin="frontend", severity=item.severity.value,
                   span=item.span.to_dict())
        for item in report.diagnostics
    ]
    exit_code = 1 if report.status == "error" else 0
    status = "ok" if report.status == "supported" else "failed"
    return build_envelope(
        command="analyze", stage="analyze", status=status, exit_code=exit_code,
        diagnostics=diagnostics, result=json.loads(render_json(report)),
    ), exit_code


_CHECK_STATUS = {"pass": ("ok", 0), "fail": ("failed", 1), "error": ("error", 2)}


def check_envelope(run_dir: Path, spec_path: Path, *, expect_spec_sha256: str | None,
                   output: Path | None) -> tuple[dict, int]:
    try:
        _check_output_destination(output)
        result = evaluate_check(run_dir, spec_path, expect_spec_sha256=expect_spec_sha256)
        status, exit_code = _CHECK_STATUS[result["status"]]
        artifacts = []
        if output is not None:
            write_result(result, output)
            artifacts.append(artifact("result", output))
        return build_envelope(command="check", stage="check", status=status, exit_code=exit_code,
                              artifacts=artifacts, result=result), exit_code
    except CheckError as exc:
        error = diagnostic(exc.code, exc.message, origin="check")
    except OSError as exc:
        error = diagnostic("CHK-IO", str(exc), origin="check")
    return build_envelope(command="check", stage="check", status="error", exit_code=2,
                          diagnostics=[error]), 2


class EnvelopeUnsupported(Exception):
    """The requested flow has no envelope form; the message is a usage text."""


_SIMULATION_CODES = {"source": "AF7001", "testbench": "AF7002", "openvaf": "AF7003",
                     "ngspice": "AF7004", "output": "AF7005"}


def _frontend_diagnostic(item) -> dict:
    return diagnostic(item.code, item.message, origin="frontend", severity=item.severity.value,
                      span=item.span.to_dict())


def _short(detail: str) -> str:
    lines = [line.strip() for line in detail.splitlines() if line.strip()]
    return (lines[0] if lines else "no detail")[:200]


def classify_exception(exc: BaseException, *, stage: str) -> tuple[str, str, list[dict], list[dict]]:
    """Map a library exception to (stage, status, diagnostics, logs)."""
    if isinstance(exc, IRBuildError):
        return stage, "failed", [_frontend_diagnostic(exc.diagnostic)], []
    if isinstance(exc, BackendLoweringError):
        return stage, "failed", [diagnostic("AF6001", str(exc), origin="lowering", span=exc.span.to_dict())], []
    if isinstance(exc, IRValidationError):
        return stage, "failed", [diagnostic("AF7006", f"invalid AMS-IR: {exc}", origin="lowering")], []
    if isinstance(exc, SimulationError):
        stage_name, code = exc.stage, _SIMULATION_CODES[exc.stage]
        if stage_name == "output" and exc.model_fault:
            stage_name, code = "testbench", "AF7002"  # deck faults are raised with stage "output"
        message = exc.detail if stage_name not in ("openvaf", "ngspice") else f"{stage_name} failed: {_short(exc.detail)}"
        logs = []
        if stage_name in ("openvaf", "ngspice"):
            logs = [log_entry(stage_name, name, text)
                    for name, text in (("stdout", exc.stdout), ("stderr", exc.stderr)) if text]
        status = "failed" if exc.model_fault else "error"
        return stage_name, status, [diagnostic(code, message, origin="tool")], logs
    if isinstance(exc, UnicodeError):  # undecodable source text is a fault of the model's input
        return stage, "failed", [diagnostic("AF7001", f"source is not valid UTF-8: {exc}", origin="tool")], []
    if isinstance(exc, OSError):
        code = "AF7005" if stage == "output" else "AF7001"
        return stage, "error", [diagnostic(code, str(exc), origin="tool")], []
    raise exc


def _failure(command: str, stage: str, exc: BaseException, exit_code: int = 1) -> tuple[dict, int]:
    stage, status, diagnostics, logs = classify_exception(exc, stage=stage)
    return build_envelope(command=command, stage=stage, status=status, exit_code=exit_code,
                          diagnostics=diagnostics, logs=logs), exit_code


def _domains(result):
    processes = result.semantic_module.processes if result.semantic_module else ()
    has_event = any(process.domain is Domain.EVENT for process in processes)
    has_analog = any(process.domain is Domain.ANALOG for process in processes)
    return processes, has_event, has_analog


def _mixed_diagnostic(processes, message: str) -> dict:
    process = next(item for item in processes if item.domain is Domain.EVENT)
    return diagnostic("AF5001", message, origin="frontend", span=process.span.to_dict())


def compile_ir_envelope(source: str, output: str) -> tuple[dict, int]:
    output_path, temporary = Path(output), None
    try:
        Path(source).read_bytes()
        result = analyze_source(Path(source))
        processes, has_event, has_analog = _domains(result)
        if has_event and has_analog:
            return build_envelope(
                command="compile", stage="ir", status="failed", exit_code=1,
                diagnostics=[_mixed_diagnostic(processes, "mixed-domain sources cannot be emitted as event-only IR")],
            ), 1
        module = build_event_ir(result) if has_event else build_analog_ir(result)
        rendered = render_ir_json(module)
    except (OSError, UnicodeError, IRBuildError, IRValidationError) as exc:
        return _failure("compile", "source" if isinstance(exc, (OSError, UnicodeError)) else "ir", exc)
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=output_path.parent,
                                         prefix=f".{output_path.name}.amsforge-", delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(rendered)
        os.replace(temporary, output_path)
        temporary = None
    except (OSError, UnicodeError) as exc:
        return _failure("compile", "output", exc)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return build_envelope(command="compile", stage="ir", status="ok", exit_code=0,
                          artifacts=[artifact("ir", output)]), 0


def compile_backend_envelope(source: str, output_dir: str) -> tuple[dict, int]:
    try:
        Path(source).read_bytes()
        veriloga, netlist = render_backend_source(Path(source))
    except (OSError, UnicodeError, IRBuildError, BackendLoweringError, IRValidationError) as exc:
        return _failure("compile", "source" if isinstance(exc, (OSError, UnicodeError)) else "backend", exc)
    try:
        publish_backend_artifacts(Path(output_dir), veriloga, netlist)
    except (OSError, UnicodeError) as exc:
        return _failure("compile", "output", exc)
    artifacts = [artifact(name, Path(output_dir) / name) for name in ("model.cir", "model.va")]
    return build_envelope(command="compile", stage="backend", status="ok", exit_code=0, artifacts=artifacts), 0


def simulate_envelope(source: str, testbench: str, output_dir: str) -> tuple[dict, int]:
    source_path = Path(source)
    try:
        analysis = analyze_text(source_path.read_bytes().decode("utf-8"), str(source_path))
    except (OSError, UnicodeError) as exc:
        return _failure("simulate", "source", exc)
    if analysis.semantic_module is None or not analysis.semantic_module.processes:
        if analysis.diagnostics:
            first = _frontend_diagnostic(analysis.diagnostics[0])
        else:
            message = ("analysis produced no semantic module" if analysis.semantic_module is None
                       else "source has no executable process")
            first = diagnostic("AF5001", message, origin="frontend")
        return build_envelope(command="simulate", stage="simulate", status="failed", exit_code=1,
                              diagnostics=[first]), 1
    processes, has_event, has_analog = _domains(analysis)
    if has_event and has_analog:
        return build_envelope(
            command="simulate", stage="simulate", status="failed", exit_code=2,
            diagnostics=[_mixed_diagnostic(processes, "mixed-domain simulation is not supported")],
        ), 2
    if has_event:
        raise EnvelopeUnsupported("--format envelope supports only pure-analog simulation")
    try:
        run_simulation(source_path, Path(testbench), Path(output_dir))
    except (OSError, UnicodeError, IRBuildError, BackendLoweringError, IRValidationError, SimulationError) as exc:
        return _failure("simulate", "simulate", exc)
    run = Path(output_dir)
    artifacts = [artifact(item.name, item) for item in sorted(run.iterdir()) if item.is_file()]
    return build_envelope(command="simulate", stage="simulate", status="ok", exit_code=0,
                          artifacts=artifacts), 0
