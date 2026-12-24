# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Lock-enforcing harness helper for AI-driven Verilog-AMS model iteration.

The helper never imports amsforge: every verdict comes from the CLI. It makes
changes to human-owned files detectable, enforces stage order and an attempt
limit, and tells the agent what to do next. It cannot stop an agent that has
the same file permissions as the human (see docs/AGENT_SKILL.md).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Sequence

SCHEMA_VERSION = "1.0"
ORDER = ("analyze", "compile", "simulate", "check")
DEFAULT_MAX_ATTEMPTS = 8
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
TIMEOUTS = {"analyze": 120, "compile": 120, "simulate": 600, "check": 120}
EXCERPT_BYTES = 2000


class HarnessProblem(Exception):
    """A condition the helper reports as a HAR-* diagnostic and stops on."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def canonical(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":")) + "\n"


def sha256_file(path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def decide(stage: str | None, status: str | None) -> tuple[str, str | None]:
    """The next action as a pure function of the last stage result."""
    if stage is None:
        return "proceed", ORDER[0]
    if status == "ok":
        if stage == ORDER[-1]:
            return "done", None
        return "proceed", ORDER[ORDER.index(stage) + 1]
    if status == "failed":
        return "fix_model", None
    return "stop_human", None


def block(session, *, attempt=0, max_attempts=None, stage=None, lock="unchecked", next_action="stop_human", next_stage=None) -> dict:
    return {"session": str(session), "attempt": attempt, "max_attempts": max_attempts, "stage": stage,
            "lock": lock, "next": next_action, "next_stage": next_stage}


def emit(harness: dict, envelope: dict | None, diagnostics: list[dict]) -> int:
    document = {"schema_version": SCHEMA_VERSION, "harness": harness, "envelope": envelope, "diagnostics": diagnostics}
    sys.stdout.write(canonical(document))
    return 2 if harness["next"] == "stop_human" else 0


def _problem(session, exc: HarnessProblem, **fields) -> int:
    return emit(block(session, **fields), None, [{"code": exc.code, "message": exc.message}])


# ---- session files ----------------------------------------------------------------------------

def read_lock(session: Path) -> dict:
    try:
        return json.loads((Path(session) / "lock.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise HarnessProblem("HAR-SESSION", f"no usable session at '{session}': {exc}") from exc


def read_state(session: Path) -> dict:
    try:
        return json.loads((Path(session) / "state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise HarnessProblem("HAR-SESSION", f"no usable session state at '{session}': {exc}") from exc


def write_state(session: Path, state: dict) -> None:
    target = Path(session) / "state.json"
    temporary = target.with_name(f".state.json.{os.getpid()}")
    temporary.write_text(canonical(state), encoding="utf-8")
    os.replace(temporary, target)


def locked_files(lock: dict) -> list[dict]:
    entries = [{"role": "spec", **lock["spec"]}, {"role": "deck", **lock["deck"]}]
    entries += [{"role": "reference", **item} for item in lock["references"]]
    return entries


def verify_lock(lock: dict) -> list[dict]:
    problems = []
    for entry in locked_files(lock):
        path = Path(entry["path"])
        try:
            current = sha256_file(path) if path.is_file() else None
        except OSError:
            current = None
        if current is None:
            problems.append({"role": entry["role"], "path": entry["path"], "problem": "missing"})
        elif current != entry["sha256"]:
            problems.append({"role": entry["role"], "path": entry["path"], "problem": "changed"})
    return problems


def _lock_problem(problems: list[dict]) -> HarnessProblem:
    detail = "; ".join(f"{p['role']} {p['path']} {p['problem']}" for p in problems)
    return HarnessProblem("HAR-LOCK", f"human-owned files differ from the lock: {detail}")


def furthest_stage(state: dict) -> str | None:
    done = [stage for stage in ORDER if stage in state.get("stages", {})]
    return done[-1] if done else None


# ---- init ---------------------------------------------------------------------------------------

def _regular_file(path: Path, what: str) -> Path:
    if path.is_symlink() or not path.is_file():
        raise HarnessProblem("HAR-INPUT", f"{what} '{path}' must be an existing regular file (not a symlink)")
    return path.resolve()


def _references(spec: Path) -> list[Path]:
    try:
        document = json.loads(spec.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise HarnessProblem("HAR-INPUT", f"spec file is not readable JSON: {exc}") from exc
    requirements = document.get("requirements") if isinstance(document, dict) else None
    if not isinstance(requirements, list):
        raise HarnessProblem("HAR-INPUT", "spec file must be an object with a 'requirements' list")
    base = spec.parent.resolve()
    found: dict[str, Path] = {}
    for requirement in requirements:
        reference = requirement.get("reference") if isinstance(requirement, dict) else None
        if reference is None:
            continue
        name = reference.get("path") if isinstance(reference, dict) else None
        if not isinstance(name, str) or not name:
            raise HarnessProblem("HAR-INPUT", "a requirement has a reference without a path")
        candidate = base / name
        if candidate.is_symlink() or not candidate.is_file():
            raise HarnessProblem("HAR-INPUT", f"reference '{name}' is missing or a symlink")
        resolved = candidate.resolve()
        if base not in resolved.parents:
            raise HarnessProblem("HAR-INPUT", f"reference '{name}' lies outside the spec directory")
        found[str(resolved)] = resolved
    return [found[key] for key in sorted(found)]


def _make_read_only(paths: list[Path]) -> bool:
    try:
        for path in paths:
            os.chmod(path, os.stat(path).st_mode & ~0o222)
    except OSError:
        return False
    return True


def cmd_init(args) -> int:
    session = Path(args.session)
    try:
        if args.expect_spec_sha256 is not None and not _HEX64.match(args.expect_spec_sha256):
            raise HarnessProblem("HAR-INPUT", "--expect-spec-sha256 must be 64 lowercase hex digits")
        if args.max_attempts < 1:
            raise HarnessProblem("HAR-INPUT", "--max-attempts must be at least 1")
        if os.path.lexists(session):
            raise HarnessProblem("HAR-SESSION", f"session '{session}' already exists")
        if not session.parent.is_dir():
            raise HarnessProblem("HAR-INPUT", f"parent directory of session '{session}' does not exist")
        spec = _regular_file(Path(args.spec), "spec file")
        deck = _regular_file(Path(args.deck), "deck")
        references = _references(spec)
        spec_hash = sha256_file(spec)
        if args.expect_spec_sha256 is not None and args.expect_spec_sha256 != spec_hash:
            raise HarnessProblem("HAR-INPUT", "spec file SHA-256 differs from --expect-spec-sha256")
        readonly = _make_read_only([spec, deck, *references])
        lock = {"schema_version": SCHEMA_VERSION, "spec": {"path": str(spec), "sha256": spec_hash},
                "deck": {"path": str(deck), "sha256": sha256_file(deck)},
                "references": [{"path": str(p), "sha256": sha256_file(p)} for p in references],
                "max_attempts": args.max_attempts, "python": sys.executable, "readonly": readonly}
        temporary = session.parent / f".{session.name}.init-{os.getpid()}"
        temporary.mkdir()
        try:
            (temporary / "lock.json").write_text(canonical(lock), encoding="utf-8")
            (temporary / "state.json").write_text(
                canonical({"attempt": 0, "closed": False, "model_sha256": None, "stages": {}}), encoding="utf-8")
            os.rename(temporary, session)
        except OSError as exc:
            for child in temporary.glob("*"):
                child.unlink()
            temporary.rmdir()
            raise HarnessProblem("HAR-SESSION", f"session could not be created: {exc}") from exc
    except HarnessProblem as exc:
        return _problem(session, exc, max_attempts=None)
    return emit(block(session, attempt=0, max_attempts=args.max_attempts, lock="ok",
                      next_action="proceed", next_stage=ORDER[0]), None, [])


# ---- status -------------------------------------------------------------------------------------

def session_view(session: Path):
    """(lock, state, harness block, diagnostics) for an existing session."""
    lock, state = read_lock(session), read_state(session)
    problems = verify_lock(lock)
    stage = furthest_stage(state)
    status = state.get("stages", {}).get(stage) if stage else None
    diagnostics: list[dict] = []
    if problems:
        exc = _lock_problem(problems)
        diagnostics.append({"code": exc.code, "message": exc.message})
        next_action, next_stage = "stop_human", None
    elif state.get("closed"):
        next_action, next_stage = "done", None
    else:
        next_action, next_stage = decide(stage, status)
        if next_action == "fix_model" and state["attempt"] >= lock["max_attempts"]:
            diagnostics.append({"code": "HAR-ATTEMPTS", "message": f"attempt limit {lock['max_attempts']} reached"})
            next_action = "stop_human"
    return lock, state, block(session, attempt=state["attempt"], max_attempts=lock["max_attempts"], stage=stage,
                              lock="violated" if problems else "ok", next_action=next_action,
                              next_stage=next_stage), diagnostics


def cmd_status(args) -> int:
    session = Path(args.session)
    try:
        _, _, harness, diagnostics = session_view(session)
    except HarnessProblem as exc:
        return _problem(session, exc)
    return emit(harness, None, diagnostics)


# ---- stage ----------------------------------------------------------------------------------------

def build_command(stage: str, lock: dict, model: Path, attempt_dir: Path) -> list[str]:
    base = [lock["python"], "-m", "amsforge"]
    tail = ["--format", "envelope"]
    if stage == "analyze":
        return [*base, "analyze", str(model), *tail]
    if stage == "compile":
        return [*base, "compile", str(model), "--backend", "ngspice", "--output-dir", str(attempt_dir / "backend"), *tail]
    if stage == "simulate":
        return [*base, "simulate", str(model), "--testbench", lock["deck"]["path"],
                "--output-dir", str(attempt_dir / "run"), *tail]
    return [*base, "check", "--run", str(attempt_dir / "run"), "--spec", lock["spec"]["path"],
            "--expect-spec-sha256", lock["spec"]["sha256"], *tail]


def _validate_model(path, lock: dict) -> Path:
    candidate = Path(path)
    if candidate.is_symlink() or not candidate.is_file():
        raise HarnessProblem("HAR-INPUT", f"model '{candidate}' must be an existing regular file (not a symlink)")
    resolved = candidate.resolve()
    if str(resolved) in {entry["path"] for entry in locked_files(lock)}:
        raise HarnessProblem("HAR-INPUT", "the model must not be a human-owned locked file")
    return resolved


def _excerpt(data: bytes) -> str:
    return data[:EXCERPT_BYTES].decode("utf-8", errors="replace")


def _envelope_shape_ok(document) -> bool:
    return (isinstance(document, dict) and isinstance(document.get("schema_version"), str)
            and document["schema_version"].startswith("1.") and document.get("status") in ("ok", "failed", "error")
            and isinstance(document.get("stage"), str) and isinstance(document.get("exit_code"), int)
            and not isinstance(document.get("exit_code"), bool))


def _run_stage(session: Path, lock: dict, state: dict, stage: str, model: Path, timeout: float | None):
    """Run one stage; return the parsed envelope. Records the stage status in state."""
    attempt_dir = session / f"attempt-{state['attempt']:02d}"
    command = build_command(stage, lock, model, attempt_dir)
    state["stages"][stage] = "started"
    write_state(session, state)

    def fail(code: str, message: str):
        state["stages"][stage] = "error"
        write_state(session, state)
        raise HarnessProblem(code, message)

    try:
        completed = subprocess.run(command, capture_output=True, timeout=timeout or TIMEOUTS[stage])
    except subprocess.TimeoutExpired:
        fail("HAR-TIMEOUT", f"{stage} did not finish within {timeout or TIMEOUTS[stage]} seconds and was stopped")
    except OSError as exc:
        fail("HAR-SESSION", f"the recorded interpreter '{lock['python']}' could not be run: {exc}")
    changed = verify_lock(lock)  # detect (not prevent) a human-owned file changing while the stage ran
    if changed:
        state["stages"][stage] = "error"
        write_state(session, state)
        raise _lock_problem(changed)
    try:
        document = json.loads(completed.stdout.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        document = None
    if not _envelope_shape_ok(document):
        fail("HAR-ENVELOPE", f"amsforge {stage} produced no usable envelope (exit code {completed.returncode}); "
                             f"stdout: {_excerpt(completed.stdout)} stderr: {_excerpt(completed.stderr)}")
    (attempt_dir / f"{stage}.envelope.json").write_text(canonical(document), encoding="utf-8")
    state["stages"][stage] = document["status"]
    if stage == ORDER[-1] and document["status"] == "ok":
        state["closed"] = True
    write_state(session, state)
    return document


def cmd_stage(args) -> int:
    session, stage = Path(args.session), args.stage
    lock = state = None
    try:
        lock, state = read_lock(session), read_state(session)
        model = _validate_model(args.model, lock)
        problems = verify_lock(lock)
        if problems:
            raise _lock_problem(problems)
        if state["closed"]:
            raise HarnessProblem("HAR-CLOSED", "the session is closed: check already passed")
        if stage == ORDER[0]:
            if state["attempt"] >= lock["max_attempts"]:
                raise HarnessProblem("HAR-ATTEMPTS", f"attempt limit {lock['max_attempts']} reached")
            attempt_dir = session / f"attempt-{state['attempt'] + 1:02d}"
            if os.path.lexists(attempt_dir):
                # A crash between creating the directory and recording the attempt leaves it empty.
                if attempt_dir.is_symlink() or not attempt_dir.is_dir() or any(attempt_dir.iterdir()):
                    raise HarnessProblem("HAR-SESSION", f"'{attempt_dir}' already exists")
                attempt_dir.rmdir()
            attempt_dir.mkdir()
            state.update(attempt=state["attempt"] + 1, model_sha256=sha256_file(model), stages={})
        else:
            if state["stages"].get(ORDER[ORDER.index(stage) - 1]) != "ok" or stage in state["stages"]:
                raise HarnessProblem("HAR-ORDER", f"{stage} must follow a passing "
                                                  f"{ORDER[ORDER.index(stage) - 1]} of the current attempt, once")
            if state["model_sha256"] != sha256_file(model):
                raise HarnessProblem("HAR-MODEL-CHANGED", "the model changed since analyze; start a new attempt with analyze")
        document = _run_stage(session, lock, state, stage, model, args.timeout)
    except OSError as exc:
        return _problem(session, HarnessProblem("HAR-SESSION", f"session files could not be used: {exc}"), stage=stage)
    except HarnessProblem as exc:
        extra = {"attempt": state["attempt"], "max_attempts": lock["max_attempts"]} if state and lock else {}
        known = "violated" if exc.code == "HAR-LOCK" else ("ok" if lock else "unchecked")
        return _problem(session, exc, stage=stage, lock=known, **extra)
    next_action, next_stage = decide(stage, document["status"])
    return emit(block(session, attempt=state["attempt"], max_attempts=lock["max_attempts"], stage=stage, lock="ok",
                      next_action=next_action, next_stage=next_stage), document, [])


# ---- entry point --------------------------------------------------------------------------------

def _positive_seconds(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"'{text}' is not a number of seconds") from None
    if not math.isfinite(value) or value <= 0:
        raise argparse.ArgumentTypeError(f"'{text}' must be a positive finite number of seconds")
    return value


class _Parser(argparse.ArgumentParser):
    def error(self, message):  # report usage errors as a helper diagnostic, not argparse text
        raise HarnessProblem("HAR-INPUT", message)


def build_parser() -> argparse.ArgumentParser:
    parser = _Parser(prog="harness.py", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True, parser_class=_Parser)
    init = commands.add_parser("init", help="lock the human-owned files and create a session")
    init.add_argument("--session", required=True)
    init.add_argument("--spec", required=True)
    init.add_argument("--deck", required=True)
    init.add_argument("--max-attempts", type=int, default=DEFAULT_MAX_ATTEMPTS)
    init.add_argument("--expect-spec-sha256")
    stage = commands.add_parser("stage", help="run one loop stage through amsforge --format envelope")
    stage.add_argument("stage", choices=ORDER)
    stage.add_argument("--session", required=True)
    stage.add_argument("--model", required=True)
    stage.add_argument("--timeout", type=_positive_seconds)
    status = commands.add_parser("status", help="print the session state")
    status.add_argument("--session", required=True)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    try:
        args = build_parser().parse_args(argv)
    except HarnessProblem as exc:
        return _problem("", exc)
    return {"init": cmd_init, "stage": cmd_stage, "status": cmd_status}[args.command](args)


if __name__ == "__main__":
    raise SystemExit(main())
