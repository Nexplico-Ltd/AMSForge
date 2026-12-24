# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Create and validate revision-bound M4.1 qualification evidence."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import signal
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from scripts.release.runner_measure import terminate_process_group


_SHA256 = re.compile(r"^[0-9a-f]{64}$")


def _node_id(case: ET.Element) -> str:
    classname = case.get("classname", "")
    if classname.startswith("tests."):
        module = classname.replace(".", "/") + ".py"
    else:
        module = classname.replace(".", "/")
    return f"{module}::{case.get('name', '')}"


def parse_junit(path: Path) -> tuple[list[str], list[str], list[dict], list[str]]:
    """Return collected/executed/skipped/failed node IDs from pytest JUnit XML."""
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError as exc:
        raise ValueError(f"JUnit report is malformed or truncated: {exc}") from exc
    cases = root.findall(".//testcase")
    if not cases:
        raise ValueError("JUnit report contains no test cases")
    collected: list[str] = []
    executed: list[str] = []
    skipped: list[dict] = []
    failed: list[str] = []
    for case in cases:
        node = _node_id(case)
        collected.append(node)
        skip = case.find("skipped")
        failure = case.find("failure")
        error = case.find("error")
        if skip is not None:
            skipped.append({"node_id": node, "reason": (skip.get("message") or (skip.text or "")).strip()})
        else:
            executed.append(node)
            if failure is not None or error is not None:
                failed.append(node)
    if len(collected) != len(set(collected)):
        raise ValueError("JUnit report contains duplicate test case IDs")
    return collected, executed, skipped, failed


def _validate_report(report: dict, *, stage: dict, revision: str, optional_skips: list[dict]) -> None:
    stage_id = stage["id"]
    if report.get("schema_version") != "1.0" or report.get("stage_id") != stage_id:
        raise ValueError(f"invalid report schema or stage identity for {stage_id}")
    if report.get("revision") != revision:
        raise ValueError(f"revision mismatch in stage {stage_id}")
    if report.get("status") != "passed":
        raise ValueError(f"stage {stage_id} failed")
    commands = report.get("commands")
    if not isinstance(commands, list) or not commands or any(
        not isinstance(command, dict) or command.get("exit_code") != 0
        or not isinstance(command.get("argv"), list) or not command["argv"]
        for command in commands
    ):
        raise ValueError(f"stage {stage_id} has missing or failed commands")
    expected_command = stage.get("command_prefix", stage.get("command"))
    if not isinstance(expected_command, list) or not expected_command:
        raise ValueError(f"gate {stage_id} has no command contract")
    if any(command["argv"][:len(expected_command)] != expected_command for command in commands):
        raise ValueError(f"stage {stage_id} command does not match its gate")
    for command in commands:
        argv = command['argv']
        if 'command_prefix' in stage:
            try:
                marker = next(i for i in range(len(argv)-1) if argv[i:i+2] == ['-m', 'pytest'])
            except StopIteration:
                raise ValueError(f'stage {stage_id} command does not invoke pytest')
            suffix = argv[marker+2:]
            expected_tests = ['tests/integration/test_cdr_physical.py', '-q']
            if suffix[:len(expected_tests)] != expected_tests:
                raise ValueError(f'stage {stage_id} command uses a different test scope')
            extra = suffix[len(expected_tests):]
        else:
            extra = argv[len(expected_command):]
        if any(not isinstance(arg, str) or not arg.startswith(('--junitxml=', '--basetemp=', '--durations=')) for arg in extra):
            raise ValueError(f'stage {stage_id} command contains unsupported test selection options')
    required_flags = stage.get("environment_flags", {})
    recorded_flags = report.get("environment_flags", {})
    if not isinstance(recorded_flags, dict) or any(recorded_flags.get(key) != value for key, value in required_flags.items()):
        raise ValueError(f"stage {stage_id} is missing required environment flags")
    identity = report.get("environment_identity")
    if not isinstance(identity, dict) or not identity:
        raise ValueError(f"stage {stage_id} has no environment identity")
    hashes = report.get("evidence_hashes")
    if not isinstance(hashes, dict) or not hashes or any(not isinstance(value, str) or not _SHA256.fullmatch(value) for value in hashes.values()):
        raise ValueError(f"stage {stage_id} has missing or invalid evidence hashes")
    collected = report.get("collected_node_ids")
    executed = report.get("executed_node_ids")
    skipped = report.get("skipped_tests")
    failed = report.get("failed_node_ids")
    if not all(isinstance(value, list) for value in (collected, executed, skipped, failed)) or not collected:
        raise ValueError(f"stage {stage_id} has incomplete collected test inventory")
    if len(collected) != len(set(collected)) or len(executed) != len(set(executed)):
        raise ValueError(f"stage {stage_id} has duplicate test IDs")
    if failed:
        raise ValueError(f"stage {stage_id} has failed tests")
    if not set(executed).issubset(collected):
        raise ValueError(f"stage {stage_id} executed tests absent from collection")
    skip_by_node = {item.get("node_id"): item.get("reason", "") for item in skipped if isinstance(item, dict)}
    if len(skip_by_node) != len(skipped) or set(skip_by_node) & set(executed):
        raise ValueError(f"stage {stage_id} has malformed skip inventory")
    expected_nodes = report.get('expected_node_ids')
    if not isinstance(expected_nodes, list) or not expected_nodes or len(expected_nodes) != len(set(expected_nodes)):
        raise ValueError(f'stage {stage_id} has no valid expected collection inventory')
    collection_command = report.get('collection_command')
    expected_collection = [arg for arg in commands[0]['argv'] if not arg.startswith('--junitxml=')] + ['--collect-only']
    if not isinstance(collection_command, dict) or collection_command.get('exit_code') != 0 or collection_command.get('timed_out', False) or collection_command.get('argv') != expected_collection:
        raise ValueError(f'stage {stage_id} has an invalid expected collection command')
    if set(collected) != set(expected_nodes):
        raise ValueError(f'stage {stage_id} collection differs from expected collection inventory')
    def optional(node):
        return any(node.startswith(rule.get('node_prefix', ''))
                   and rule.get('reason') == skip_by_node.get(node)
                   and rule.get('stage_id') in (None, stage_id)
                   for rule in optional_skips)
    for prefix in stage["required_node_prefixes"]:
        matching = [node for node in collected if node.startswith(prefix)]
        if not matching:
            raise ValueError(f"required test prefix was not collected in {stage_id}: {prefix}")
        if any(node not in executed and not optional(node) for node in matching):
            raise ValueError(f"required test was not executed in {stage_id}: {prefix}")
    if set(collected) != set(executed) | set(skip_by_node) | set(failed):
        raise ValueError(f"stage {stage_id} has unclassified collected tests")
    for node, reason in skip_by_node.items():
        if node not in collected or not reason:
            raise ValueError(f"stage {stage_id} has an invalid skip record")
        allowed = any(node.startswith(rule.get("node_prefix", ""))
                      and rule.get("reason") == reason
                      and rule.get("stage_id") in (None, stage_id)
                      for rule in optional_skips)
        if not allowed:
            raise ValueError(f"optional skip is not declared for {node}: {reason}")


def validate_qualification(reports: list[dict], *, revision: str, gates: dict) -> dict:
    """Reject incomplete, mixed-revision or skipped required qualification."""
    if gates.get("schema_version") != "1.0" or not revision:
        raise ValueError("unsupported gate schema or empty revision")
    stages = gates.get("stages")
    if not isinstance(stages, list) or not stages:
        raise ValueError("gate configuration has no stages")
    expected = [item.get("id") for item in stages]
    seen = [item.get("stage_id") for item in reports]
    if len(seen) != len(set(seen)):
        raise ValueError("duplicate stage reports")
    missing = sorted(set(expected) - set(seen))
    extra = sorted(set(seen) - set(expected))
    if missing:
        raise ValueError(f"missing required stages: {', '.join(missing)}")
    if extra:
        raise ValueError(f"unexpected stages: {', '.join(extra)}")
    by_id = {item["stage_id"]: item for item in reports}
    for stage in stages:
        _validate_report(by_id[stage["id"]], stage=stage, revision=revision, optional_skips=gates.get("optional_skips", []))
    return {"schema_version": "1.0", "revision": revision, "status": "passed", "stage_ids": expected}


def _capture_command(argv: list[str], *, timeout: float, environment: dict,
                     stream_to: tuple[Path, Path] | None = None) -> tuple[int, str, str, bool]:
    """Capture a command and stop its complete process group on timeout.

    With stream_to, stdout and stderr go straight to those files while the command runs, so a stage
    that dies (a full disk, a runner cancel) still leaves its partial log; the text is read back.
    """
    handles = []
    if stream_to is None:
        process = subprocess.Popen(argv, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   start_new_session=True, env=environment)
    else:
        for path in stream_to:
            path.parent.mkdir(parents=True, exist_ok=True)
            handles.append(open(path, "wb"))
        process = subprocess.Popen(argv, stdout=handles[0], stderr=handles[1],
                                   start_new_session=True, env=environment)

    def finish(code: int, out, err, timed_out: bool):
        for handle in handles:
            handle.close()
        if stream_to is not None:
            out, err = (path.read_text(encoding="utf-8", errors="replace") for path in stream_to)
        return code, out, err, timed_out

    def wait(limit: float):
        if stream_to is None:
            return process.communicate(timeout=limit)
        process.wait(timeout=limit)
        return None, None

    try:
        out, err = wait(timeout)
        return finish(process.returncode, out, err, False)
    except subprocess.TimeoutExpired:
        terminate_process_group(process)
        try:
            out, err = wait(3)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            out, err = wait(3)
        return finish(124, out, err, True)


def run_stage(*, stage_id: str, revision: str, argv: list[str], junit: Path,
              identity: Path, output: Path, stdout: Path, stderr: Path,
              evidence: list[Path], timeout_seconds: int,
              environment_flag_names: list[str]) -> int:
    """Run one command and persist a report and its captured evidence."""
    timed_out = False
    expected_nodes = []
    collection = None
    started = time.monotonic()
    environment = os.environ.copy()
    environment.pop("PYTEST_ADDOPTS", None)
    environment.pop("PYTEST_PLUGINS", None)
    try:
        marker = next((i for i in range(len(argv)-1) if argv[i:i+2] == ['-m', 'pytest']), None)
        if marker is not None:
            collection_argv = [arg for arg in argv if not arg.startswith('--junitxml=')]
            collection_argv += ['--collect-only']
            collection_code, collection_out, collection_err, timed_out = _capture_command(
                collection_argv, timeout=min(timeout_seconds, 120), environment=environment)
            expected_nodes = [line.strip() for line in collection_out.splitlines()
                              if line.startswith('tests/') and '::' in line and not line.startswith('tests/ ')]
            collection = {'argv': collection_argv, 'exit_code': collection_code,
                          'stdout': collection_out, 'stderr': collection_err, 'timed_out': timed_out}
            if collection_code or not expected_nodes:
                return_code, out, err = collection_code or 1, collection_out, collection_err or 'expected collection failed or collected no tests'
            else:
                return_code, out, err, timed_out = _capture_command(argv, timeout=timeout_seconds, environment=environment,
                                                                    stream_to=(stdout, stderr))
        else:
            return_code, out, err, timed_out = _capture_command(argv, timeout=timeout_seconds, environment=environment,
                                                                stream_to=(stdout, stderr))
    except OSError as exc:
        return_code, out, err = 127, '', str(exc)
    except ValueError as exc:
        return_code, out, err = 1, '', str(exc)
    stdout.parent.mkdir(parents=True, exist_ok=True)
    stderr.parent.mkdir(parents=True, exist_ok=True)
    stdout.write_text(out, encoding="utf-8")
    stderr.write_text(err, encoding="utf-8")
    try:
        environment_identity = json.loads(identity.read_text(encoding="utf-8"))
        if not isinstance(environment_identity, dict) or not environment_identity:
            raise ValueError("environment identity must be a nonempty JSON object")
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        environment_identity = {}
        identity_error = str(exc)
    else:
        identity_error = None
    report = {"schema_version": "1.0", "stage_id": stage_id, "revision": revision,
              "commands": [{"argv": argv, "exit_code": return_code, "timeout_seconds": timeout_seconds,
                            "timed_out": timed_out,
                            "elapsed_seconds": round(time.monotonic() - started, 3)}],
              "environment_flags": {name: os.environ.get(name) for name in environment_flag_names},
              "environment_identity": environment_identity,
              "expected_node_ids": expected_nodes, "collection_command": collection,
              "collected_node_ids": [], "executed_node_ids": [], "skipped_tests": [],
              "failed_node_ids": [], "evidence_hashes": {}, "status": "failed"}
    if identity_error:
        report["report_error"] = f"environment identity: {identity_error}"
    junit_valid = True
    try:
        collected, executed, skipped, failed = parse_junit(junit)
        report.update(collected_node_ids=collected, executed_node_ids=executed,
                      skipped_tests=skipped, failed_node_ids=failed)
    except (OSError, ValueError) as exc:
        junit_valid = False
        report["report_error"] = f"JUnit report: {exc}"
    evidence_errors = []
    for path in [junit, identity, stdout, stderr, *evidence]:
        try:
            if path.is_dir():
                files = sorted(item for item in path.rglob("*") if item.is_file())
                if not files:
                    raise ValueError(f"evidence directory is empty: {path}")
                for item in files:
                    key = f"{path}/{item.relative_to(path).as_posix()}"
                    report["evidence_hashes"][key] = hashlib.sha256(item.read_bytes()).hexdigest()
            elif path.is_file():
                report["evidence_hashes"][str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
            else:
                raise ValueError(f"evidence path is missing: {path}")
        except OSError as exc:
            evidence_errors.append(f"cannot hash evidence {path}: {exc}")
        except ValueError as exc:
            evidence_errors.append(str(exc))
    if evidence_errors:
        report["report_error"] = "; ".join(filter(None, (report.get("report_error"), *evidence_errors)))
    if return_code == 0 and not report["failed_node_ids"] and junit_valid and not evidence_errors and identity_error is None:
        report["status"] = "passed"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    return return_code if report["status"] == "passed" else (return_code or 1)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    run = sub.add_parser("run-stage")
    for flag in ("stage-id", "revision", "junit", "identity", "output", "stdout", "stderr"):
        run.add_argument(f"--{flag}", required=True)
    run.add_argument("--timeout-seconds", type=int, default=3600)
    run.add_argument("--evidence", action="append", default=[])
    run.add_argument("--environment-flag", action="append", default=[])
    run.add_argument("command", nargs=argparse.REMAINDER)
    validate = sub.add_parser("validate")
    validate.add_argument("--gates", required=True, type=Path)
    validate.add_argument("--reports", required=True, type=Path)
    validate.add_argument("--revision", required=True)
    validate.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    if args.action == "run-stage":
        command = args.command[1:] if args.command[:1] == ["--"] else args.command
        if not command:
            parser.error("run-stage requires a command after --")
        return run_stage(stage_id=args.stage_id, revision=args.revision, argv=command,
                         junit=Path(args.junit), identity=Path(args.identity), output=Path(args.output),
                         stdout=Path(args.stdout), stderr=Path(args.stderr), evidence=[Path(p) for p in args.evidence],
                         timeout_seconds=args.timeout_seconds, environment_flag_names=args.environment_flag)
    gates = json.loads(args.gates.read_text(encoding="utf-8"))
    reports = json.loads(args.reports.read_text(encoding="utf-8"))
    try:
        result = validate_qualification(reports, revision=args.revision, gates=gates)
    except ValueError as exc:
        result = {"schema_version": "1.0", "revision": args.revision, "status": "failed", "error": str(exc)}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    return 0 if result["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
