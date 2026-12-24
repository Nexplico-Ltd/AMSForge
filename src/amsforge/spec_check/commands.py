# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""The `amsforge check` command: exit codes 0 pass, 1 failed, 2 anything else."""
import hashlib
from pathlib import Path
import re
import sys

from amsforge.verification.jsonio import canonical_json
from amsforge.verification.publish import publish_report

from .errors import CheckError
from .evaluate import build_result, evaluate_spec
from .files import read_regular_file
from .run import load_run
from .spec import parse_spec
from .trace import parse_reference_csv

_EXIT = {"pass": 0, "fail": 1, "error": 2}
_SHA = re.compile(r"^[0-9a-f]{64}$")


def _check_output_destination(output: Path | None) -> None:
    if output is None:
        return
    if not output.parent.is_dir():
        raise CheckError("CHK-OUTPUT", f"output parent does not exist: {output.parent}")
    if output.exists() or output.is_symlink():
        raise CheckError("CHK-OUTPUT", f"output destination already exists: {output}")


def _load_references(spec, spec_dir: Path) -> dict:
    contents, references = {}, {}
    for requirement in spec.requirements:
        path = requirement.reference_path
        if path is None:
            continue
        if path not in contents:
            contents[path] = read_regular_file(spec_dir, path)
        if hashlib.sha256(contents[path]).hexdigest() != requirement.reference_sha256:
            raise CheckError("CHK-REF-HASH", f"{path} does not match the sha256 declared by requirement {requirement.id}")
        if path not in references:
            references[path] = parse_reference_csv(contents[path])
    return references


def evaluate_check(run_dir: Path, spec_path: Path, *, expect_spec_sha256: str | None) -> dict:
    """Evaluate a spec against a run and return the native result; raises CheckError or OSError."""
    run_dir, spec_path = Path(run_dir), Path(spec_path)
    if expect_spec_sha256 is not None and not _SHA.match(expect_spec_sha256):
        raise CheckError("CHK-SPEC-HASH", "--expect-spec-sha256 must be 64 lowercase hex digits")
    spec_bytes = read_regular_file(spec_path.parent, spec_path.name)
    spec_sha256 = hashlib.sha256(spec_bytes).hexdigest()
    if expect_spec_sha256 is not None and spec_sha256 != expect_spec_sha256:
        raise CheckError("CHK-SPEC-HASH", f"spec sha256 {spec_sha256} does not match the expected value")
    spec = parse_spec(spec_bytes)
    run = load_run(run_dir)
    references = _load_references(spec, spec_path.parent)
    return build_result(spec_path=str(spec_path), spec_sha256=spec_sha256, run_dir=str(run_dir),
                        run=run, requirements=evaluate_spec(spec, run, references))


def write_result(result: dict, output: Path | None) -> None:
    """Print the canonical result, or publish it atomically to a new file."""
    rendered = canonical_json(result).decode("utf-8")
    if output is None:
        sys.stdout.write(rendered)
        return
    try:
        publish_report(output, rendered)
    except (FileExistsError, FileNotFoundError) as exc:
        raise CheckError("CHK-OUTPUT", str(exc)) from exc


def run_check(run_dir: Path, spec_path: Path, *, expect_spec_sha256: str | None, output: Path | None) -> int:
    try:
        _check_output_destination(output)
        result = evaluate_check(run_dir, spec_path, expect_spec_sha256=expect_spec_sha256)
        write_result(result, output)
        return _EXIT[result["status"]]
    except CheckError as exc:
        print(f"amsforge check: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"amsforge check: CHK-IO: {exc}", file=sys.stderr)
        return 2
