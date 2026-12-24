# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from __future__ import annotations

from amsforge.runtime.rust_core.loader import RustEngineError

import argparse
import os
from pathlib import Path
import sys
import tempfile
from collections.abc import Sequence

from amsforge.backends.ngspice.compile import render_backend_source
from amsforge.backends.ngspice.lower import BackendLoweringError
from amsforge.backends.ngspice.publish import publish_backend_artifacts
from amsforge.backends.ngspice.simulate import SimulationError, run_simulation
from amsforge.frontend.analyzer import analyze_source, analyze_text
from amsforge.frontend.diagnostics import Diagnostic
from amsforge.frontend.semantic import Domain
from amsforge.frontend.report import build_report, render_json, render_text
from amsforge.ir import build_event_ir
from amsforge.ir.build import IRBuildError, build_analog_ir
from amsforge.ir.codec import render_ir_json
from amsforge.ir.validate import IRValidationError
from amsforge.runtime.event_values import EventExecutionError
from amsforge.runtime.event_publish import run_event_simulation


def _run_analyze(source: str, output_format: str) -> int:
    source_path = Path(source)
    try:
        source_path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        print(f"amsforge: unable to read source file '{source}': {exc}", file=sys.stderr)
        return 1

    report = build_report(analyze_source(source_path), source)
    rendered = render_json(report) if output_format == "json" else render_text(report)
    sys.stdout.write(rendered)
    return 1 if report.status == "error" else 0


def _format_diagnostic(diagnostic: Diagnostic) -> str:
    position = diagnostic.span.start
    return (
        f"{diagnostic.span.path}:{position.line}:{position.column}: "
        f"{diagnostic.severity.value}: {diagnostic.code}: {diagnostic.message}"
    )


def _run_compile(source: str, output: str) -> int:
    source_path = Path(source)
    output_path = Path(output)
    temporary_path: Path | None = None

    try:
        result = analyze_source(source_path)
    except (OSError, UnicodeError) as exc:
        print(f"amsforge: unable to read source file '{source}': {exc}", file=sys.stderr)
        return 1

    try:
        processes = result.semantic_module.processes if result.semantic_module else ()
        has_event = any(process.domain is Domain.EVENT for process in processes)
        has_analog = any(process.domain is Domain.ANALOG for process in processes)
        if has_event and has_analog:
            event_process = next(process for process in processes if process.domain is Domain.EVENT)
            position = event_process.span.start
            print(
                f"{event_process.span.path}:{position.line}:{position.column}: "
                "error: AF5001: mixed-domain sources cannot be emitted as event-only IR",
                file=sys.stderr,
            )
            return 1
        module = build_event_ir(result) if has_event else build_analog_ir(result)
        rendered = render_ir_json(module)
    except IRBuildError as exc:
        print(_format_diagnostic(exc.diagnostic), file=sys.stderr)
        return 1
    except IRValidationError as exc:
        print(f"amsforge: invalid AMS-IR: {exc}", file=sys.stderr)
        return 1

    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=output_path.parent,
            prefix=f".{output_path.name}.amsforge-",
            delete=False,
        ) as handle:
            temporary_path = Path(handle.name)
            handle.write(rendered)
            handle.flush()
        os.replace(temporary_path, output_path)
        temporary_path = None
    except (OSError, UnicodeError) as exc:
        print(f"amsforge: unable to write IR output '{output}': {exc}", file=sys.stderr)
        return 1
    finally:
        if temporary_path is not None:
            try:
                temporary_path.unlink()
            except FileNotFoundError:
                pass

    return 0


def _run_backend_compile(source: str, output_dir: str) -> int:
    source_path = Path(source)
    try:
        veriloga, netlist = render_backend_source(source_path)
    except (OSError, UnicodeError) as exc:
        print(f"amsforge: unable to read source file '{source}': {exc}", file=sys.stderr)
        return 1
    except IRBuildError as exc:
        print(_format_diagnostic(exc.diagnostic), file=sys.stderr)
        return 1
    except BackendLoweringError as exc:
        position = exc.span.start
        print(
            f"{exc.span.path}:{position.line}:{position.column}: "
            f"error: AF6001: {exc}",
            file=sys.stderr,
        )
        return 1
    except IRValidationError as exc:
        print(f"amsforge: invalid AMS-IR: {exc}", file=sys.stderr)
        return 1

    try:
        publish_backend_artifacts(Path(output_dir), veriloga, netlist)
    except (OSError, UnicodeError) as exc:
        print(
            f"amsforge: unable to publish ngspice backend output '{output_dir}': {exc}",
            file=sys.stderr,
        )
        return 1
    return 0


def _envelope_usage(command: str, message: str) -> int:
    print(f"amsforge {command}: {message}", file=sys.stderr)
    return 2


def _run_envelope(args) -> int:
    """Run analyze, compile or simulate in --format envelope mode (loop contract)."""
    from amsforge.loop_contract.adapters import (
        EnvelopeUnsupported, analyze_envelope, compile_backend_envelope, compile_ir_envelope, simulate_envelope)
    from amsforge.loop_contract.envelope import render_envelope
    command = args.command
    if args.project is not None or args.bridges is not None:
        return _envelope_usage(command, "--format envelope supports only standalone sources (no --project or --bridges)")
    if args.source is None:
        return _envelope_usage(command, "a source file is required")
    if command == "analyze":
        envelope, code = analyze_envelope(args.source)
    elif command == "compile":
        if args.emit_ir is not None:
            if args.output_dir is not None:
                return _envelope_usage(command, "--output-dir can only be used with --backend ngspice")
            envelope, code = compile_ir_envelope(args.source, args.emit_ir)
        elif args.backend == "ngspice" and args.output_dir is not None:
            envelope, code = compile_backend_envelope(args.source, args.output_dir)
        else:
            return _envelope_usage(command, "--emit-ir or --backend ngspice with --output-dir is required")
    else:
        for option in ("until_tick", "event_engine", "cosim_backend", "solver_profile", "probe_plan", "recording_policy"):
            if getattr(args, option) is not None:
                return _envelope_usage(command, f"--{option.replace('_', '-')} is not accepted with --format envelope")
        if args.testbench is None:
            return _envelope_usage(command, "--testbench is required for analog simulation")
        try:
            envelope, code = simulate_envelope(args.source, args.testbench, args.output_dir)
        except EnvelopeUnsupported as exc:
            return _envelope_usage(command, str(exc))
    sys.stdout.write(render_envelope(envelope))
    return code


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="amsforge")
    commands = parser.add_subparsers(dest="command", required=True)
    from amsforge.probes.commands import register_probe_commands,run_probe_command
    register_probe_commands(commands)
    from amsforge.backends.ngspice.inspection_commands import register_backend_commands, run_backend_command
    register_backend_commands(commands)
    verify_command = commands.add_parser("verify", help="verify saved CDR observations or source-cross execution evidence")
    verify_command.add_argument("run_dir", metavar="RUN_DIR")
    verification_mode=verify_command.add_mutually_exclusive_group(required=True)
    verification_mode.add_argument("--reference", metavar="DIR")
    verification_mode.add_argument("--source-cross", action="store_true", help="audit captured source-cross execution without native tools")
    verify_command.add_argument("--output-dir", metavar="DIR", required=True)
    report_command = commands.add_parser("report", help="render a saved verification result")
    report_command.add_argument("verification_dir", metavar="VERIFY_DIR")
    report_command.add_argument("--format", choices=("text", "markdown"), default="text")
    report_command.add_argument("--output", metavar="FILE")
    check_command = commands.add_parser("check", help="judge a pure-analog simulate run against a spec check file")
    check_command.add_argument("--run", metavar="RUN_DIR", required=True)
    check_command.add_argument("--spec", metavar="FILE", required=True)
    check_command.add_argument("--expect-spec-sha256", metavar="HEX", help="require the spec file to have this SHA-256")
    check_command.add_argument("--output", metavar="FILE", help="publish the result JSON to a new file")
    check_command.add_argument("--format", choices=("native", "envelope"), default="native",
                               help="result format (default: the native check result)")
    skill_command = commands.add_parser("skill", help="list or install the packaged agent skills")
    skill_actions = skill_command.add_subparsers(dest="skill_action", required=True)
    skill_actions.add_parser("list", help="print the packaged skill names")
    skill_install = skill_actions.add_parser("install", help="copy packaged skills into a directory you name")
    skill_install.add_argument("--dest", metavar="DIR", required=True, help="existing directory to install into")
    skill_install.add_argument("--name", action="append", metavar="SKILL", help="install only this skill (repeatable)")
    analyze = commands.add_parser("analyze", help="analyze a Verilog-AMS source file")
    analyze.add_argument("source", nargs="?", help="Verilog-AMS source file")
    analyze.add_argument("--format", choices=("text", "json", "envelope"), default="text")
    compile_command = commands.add_parser("compile", help="compile Verilog-AMS source")
    compile_command.add_argument("source", nargs="?", help="Verilog-AMS source file")
    compile_mode = compile_command.add_mutually_exclusive_group()
    compile_mode.add_argument(
        "--emit-ir", metavar="OUTPUT", help="write canonical AMS-IR JSON"
    )
    compile_mode.add_argument(
        "--backend", choices=("ngspice",), help="generate analog backend artifacts"
    )
    compile_command.add_argument(
        "--output-dir", metavar="DIR", help="publish backend artifacts into a new directory"
    )
    compile_command.add_argument("--bridges", metavar="JSON", help="explicit mixed-domain bridge configuration")
    compile_command.add_argument("--format", choices=("text", "envelope"), default="text",
                                 help="diagnostic format (default: text on stderr)")
    simulate_command = commands.add_parser("simulate", help="simulate a Verilog-AMS source")
    simulate_command.add_argument("--event-engine",choices=("python","rust"),default=None,
                                  help="event execution engine (default: rust; python is a frozen reference override)")
    simulate_command.add_argument("--cosim-backend",choices=("python","rust-hybrid","rust-native"),default=None,
                                  help="mixed-project execution worker (default: rust-native; python and rust-hybrid are frozen reference backends)")
    simulate_command.add_argument("source", nargs="?", help="Verilog-AMS source file")
    simulate_command.add_argument(
        "--testbench", metavar="DECK", help="ngspice testbench deck"
    )
    simulate_command.add_argument(
        "--until-tick", metavar="N", help="inclusive event simulation boundary"
    )
    simulate_command.add_argument(
        "--output-dir", metavar="DIR", required=True, help="simulation output directory"
    )

    simulate_command.add_argument("--format", choices=("text", "envelope"), default="text",
                                  help="diagnostic format (default: text on stderr)")
    simulate_command.add_argument("--solver-profile",metavar="JSON",help="explicit ngspice project solver precision")
    simulate_command.add_argument("--bridges", metavar="JSON", help="explicit mixed-domain bridge configuration")
    simulate_command.add_argument('--probe-plan', metavar='FILE', help='validated project probe plan')
    simulate_command.add_argument('--recording-policy', metavar='FILE', help='explicit project observation policy')

    for command_parser in (analyze,compile_command,simulate_command):
        command_parser.add_argument("--project",metavar="JSON",help="explicit source project manifest")
    analyze.add_argument("--bridges",metavar="JSON",help="optional explicit bridge configuration")
    for command_parser in (compile_command,simulate_command):
        command_parser.add_argument("--numerical-policy",metavar="JSON",help="record an explicit project numerical-policy input")

    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code)

    if args.command == 'backend':
        return run_backend_command(args)
    if args.command == 'probe':
        return run_probe_command(args)
    if args.command == "verify":
        if args.source_cross:
            from amsforge.verification.commands import run_source_cross_verify
            return run_source_cross_verify(Path(args.run_dir),Path(args.output_dir))
        from amsforge.verification.commands import run_verify
        return run_verify(Path(args.run_dir), Path(args.reference), Path(args.output_dir))
    if args.command == "report":
        from amsforge.verification.commands import run_report
        return run_report(Path(args.verification_dir), format=args.format,
                          output=Path(args.output) if args.output is not None else None)

    if args.command == "skill":
        from amsforge.agent_skills.install import SkillInstallError, install_skills, list_skills
        if args.skill_action == "list":
            for name in list_skills():
                print(name)
            return 0
        try:
            installed = install_skills(Path(args.dest), args.name)
        except SkillInstallError as exc:
            print(f"amsforge skill: {exc}", file=sys.stderr)
            return 2
        for path in installed:
            print(path)
        return 0
    if args.command == "check" and args.format == "envelope":
        from amsforge.loop_contract.adapters import check_envelope
        from amsforge.loop_contract.envelope import render_envelope
        envelope, code = check_envelope(Path(args.run), Path(args.spec), expect_spec_sha256=args.expect_spec_sha256,
                                        output=Path(args.output) if args.output is not None else None)
        sys.stdout.write(render_envelope(envelope))
        return code
    if args.command in ("analyze", "compile", "simulate") and args.format == "envelope":
        return _run_envelope(args)
    if args.command == "check":
        from amsforge.spec_check.commands import run_check
        return run_check(Path(args.run), Path(args.spec), expect_spec_sha256=args.expect_spec_sha256,
                         output=Path(args.output) if args.output is not None else None)

    if (args.source is None)==(args.project is None):
        print("amsforge: provide exactly one source or --project",file=sys.stderr)
        return 2
    if args.command == 'simulate' and (args.probe_plan is not None or args.recording_policy is not None):
        if args.project is None or args.probe_plan is None or args.recording_policy is None:
            print('amsforge simulate: --probe-plan and --recording-policy require each other and --project', file=sys.stderr)
            return 2
    if getattr(args,"numerical_policy",None) is not None and args.project is None:
        print("amsforge: --numerical-policy requires --project",file=sys.stderr)
        return 2
    if getattr(args, 'solver_profile', None) is not None and (args.project is None or args.bridges is None or args.testbench is None):
        print('amsforge: --solver-profile requires --project, --bridges, and --testbench', file=sys.stderr)
        return 2
    if args.command=="simulate" and args.project is not None:
        if args.until_tick is not None and (not args.until_tick.isascii() or not args.until_tick.isdecimal() or
                sys.get_int_max_str_digits() and len(args.until_tick)>sys.get_int_max_str_digits()):
            print("amsforge simulate: --until-tick must be a nonnegative decimal integer within conversion limits",file=sys.stderr)
            return 2
        if args.bridges is not None and (args.testbench is None or args.until_tick is None):
            print("amsforge mixed: --testbench and --until-tick are required",file=sys.stderr)
            return 2
    if args.project is not None:
        if args.command=="compile":
            if args.emit_ir is not None and args.output_dir is not None:
                print("amsforge compile: --output-dir can only be used with --backend ngspice",file=sys.stderr)
                return 2
            if args.emit_ir is None and (args.backend!='ngspice' or args.output_dir is None):
                print("amsforge compile: --emit-ir or --backend ngspice with --output-dir is required",file=sys.stderr)
                return 2
        from amsforge.project_commands import run_project_command
        return run_project_command(args)
    if args.command=="analyze" and args.bridges is not None:
        print("amsforge analyze: --bridges requires --project",file=sys.stderr)
        return 2

    if args.command == "analyze":
        return _run_analyze(args.source, args.format)
    if args.command == "compile":
        if args.emit_ir is not None:
            if args.output_dir is not None:
                print(
                    "amsforge compile: error: --output-dir can only be used with --backend ngspice",
                    file=sys.stderr,
                )
                return 2
            if args.bridges is not None:
                from amsforge.mixed_commands import run_mixed_compile
                return run_mixed_compile(args.source, args.bridges, emit_ir=args.emit_ir, output_dir=None)
            return _run_compile(args.source, args.emit_ir)
        if args.backend == "ngspice":
            if args.output_dir is None:
                print(
                    "amsforge compile: error: --output-dir is required with --backend ngspice",
                    file=sys.stderr,
                )
                return 2
            if args.bridges is not None:
                from amsforge.mixed_commands import run_mixed_compile
                return run_mixed_compile(args.source, args.bridges, emit_ir=None, output_dir=args.output_dir)
            return _run_backend_compile(args.source, args.output_dir)
        print(
            "amsforge compile: error: --emit-ir is required unless --backend ngspice is selected",
            file=sys.stderr,
        )
        return 2
    if args.command == "simulate":
        if args.project is None and args.cosim_backend is not None:
            print("amsforge simulate: --cosim-backend requires --project", file=sys.stderr)
            return 2
        if args.project is None and args.event_engine == "rust" and (args.bridges is not None or args.testbench is not None):
            print("amsforge simulate: Rust event engine requires event-only execution",file=sys.stderr)
            return 2
        until_tick = None
        if args.until_tick is not None:
            if not (args.until_tick.isascii() and args.until_tick.isdecimal()):
                print(
                    "amsforge simulate: --until-tick must be a nonnegative decimal integer",
                    file=sys.stderr,
                )
                return 2
            digit_limit = sys.get_int_max_str_digits()
            if digit_limit and len(args.until_tick) > digit_limit:
                print(
                    "amsforge simulate: --until-tick exceeds Python's integer conversion "
                    f"limit of {digit_limit} decimal digits",
                    file=sys.stderr,
                )
                return 2
            until_tick = int(args.until_tick)
        if args.bridges is not None:
            if args.testbench is None or until_tick is None:
                print("amsforge mixed: --testbench and --until-tick are required", file=sys.stderr)
                return 2
            from amsforge.mixed_commands import run_mixed_simulate
            return run_mixed_simulate(args.source, args.bridges, args.testbench, args.output_dir, until_tick)
        source_path = Path(args.source)
        try:
            source_bytes = source_path.read_bytes()
            analysis = analyze_text(source_bytes.decode("utf-8"), str(source_path))
            if analysis.semantic_module is None:
                if analysis.diagnostics:
                    print(_format_diagnostic(analysis.diagnostics[0]), file=sys.stderr)
                else:
                    print(f"{source}:1:1: error: AF5001: analysis produced no semantic module", file=sys.stderr)
                return 1
            processes = analysis.semantic_module.processes
            if not processes:
                if analysis.diagnostics:
                    print(_format_diagnostic(analysis.diagnostics[0]), file=sys.stderr)
                else:
                    span = analysis.semantic_module.span
                    print(f"{span.path}:{span.start.line}:{span.start.column}: "
                          "error: AF5001: source has no executable process", file=sys.stderr)
                return 1
            has_event = any(process.domain is Domain.EVENT for process in processes)
            has_analog = any(process.domain is Domain.ANALOG for process in processes)
            if has_event and has_analog:
                event_process = next(process for process in processes if process.domain is Domain.EVENT)
                position = event_process.span.start
                print(
                    f"{event_process.span.path}:{position.line}:{position.column}: "
                    "error: AF5001: mixed-domain simulation is not supported",
                    file=sys.stderr,
                )
                return 2
            if has_event:
                if args.testbench is not None:
                    print(
                        "amsforge simulate: --testbench is not accepted for event-only simulation",
                        file=sys.stderr,
                    )
                    return 2
                if until_tick is None and any(
                    process.kind == "always" for process in processes
                ):
                    print(
                        "amsforge simulate: --until-tick is required for always processes",
                        file=sys.stderr,
                    )
                    return 2
                try:
                    run_event_simulation(
                        source_path,
                        Path(args.output_dir),
                        source_bytes=source_bytes,
                        analysis_result=analysis,
                        until_tick=until_tick,
                        event_engine=args.event_engine,
                    )
                except (OSError, UnicodeError) as exc:
                    print(
                        f"amsforge simulate: unable to complete event simulation: {exc}",
                        file=sys.stderr,
                    )
                    return 1
                return 0
            if args.event_engine == "rust":
                print("amsforge simulate: Rust event engine requires event-only execution",file=sys.stderr)
                return 2
            if until_tick is not None:
                print(
                    "amsforge simulate: --until-tick is only accepted for event-only simulation",
                    file=sys.stderr,
                )
                return 2
            if args.testbench is None:
                print("amsforge simulate: --testbench is required for analog simulation", file=sys.stderr)
                return 2
            run_simulation(source_path, Path(args.testbench), Path(args.output_dir))
        except (OSError, UnicodeError) as exc:
            print(f"amsforge: unable to read source file '{args.source}': {exc}", file=sys.stderr)
            return 1
        except IRBuildError as exc:
            print(_format_diagnostic(exc.diagnostic), file=sys.stderr)
            return 1
        except BackendLoweringError as exc:
            position = exc.span.start
            print(
                f"{exc.span.path}:{position.line}:{position.column}: "
                f"error: AF6001: {exc}",
                file=sys.stderr,
            )
            return 1
        except IRValidationError as exc:
            print(f"amsforge: invalid AMS-IR: {exc}", file=sys.stderr)
            return 1
        except EventExecutionError as exc:
            position = exc.span.start
            print(
                f"{exc.span.path}:{position.line}:{position.column}: error: AF5101: {exc}",
                file=sys.stderr,
            )
            return 1
        except RustEngineError as exc:
            print(f"amsforge simulate: {exc}",file=sys.stderr)
            return 1
        except SimulationError as exc:
            print(f"amsforge simulate: {exc.stage}: {exc.detail}", file=sys.stderr)
            return 1
        return 0
    parser.error(f"unknown command: {args.command}")
    return 2


def entrypoint() -> None:
    raise SystemExit(main())
