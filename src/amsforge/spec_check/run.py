# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Validation and loading of a pure-analog `amsforge simulate` output directory."""
from dataclasses import dataclass
import hashlib
from pathlib import Path
import re

from amsforge.verification.jsonio import strict_json
from amsforge.verification.model import VerificationError

from .errors import CheckError
from .files import read_regular_file
from .trace import Trace, parse_trace

_SHA = re.compile(r"^[0-9a-f]{64}$")
UNBOUND = "unavailable: manifest does not hash trace.dat"


@dataclass(frozen=True)
class RunInput:
    manifest: dict
    manifest_sha256: str
    trace: Trace
    trace_sha256: str
    trace_binding: str


def _sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def load_run(run_dir: Path) -> RunInput:
    run_dir = Path(run_dir)
    try:
        raw = read_regular_file(run_dir, "manifest.json")
        manifest = strict_json(raw, "manifest.json")
    except (CheckError, VerificationError) as exc:
        raise CheckError("CHK-RUN-INVALID", f"manifest.json: {exc}") from exc
    if type(manifest) is not dict:
        raise CheckError("CHK-RUN-INVALID", "manifest.json: expected an object")
    if "bridges_sha256" in manifest or "testbench_sha256" not in manifest:
        raise CheckError("CHK-RUN-UNSUPPORTED",
                         "only pure-analog 'amsforge simulate SOURCE --testbench DECK' runs are supported")
    if manifest.get("schema_version") != "1.0" or manifest.get("status") != "completed":
        raise CheckError("CHK-RUN-INVALID", "manifest.json: expected schema_version 1.0 and status completed")
    for key in ("source_sha256", "testbench_sha256"):
        if type(manifest.get(key)) is not str or not _SHA.match(manifest[key]):
            raise CheckError("CHK-RUN-INVALID", f"manifest.json: {key} is missing or not a SHA-256")
    try:
        deck = read_regular_file(run_dir, "testbench.cir")
    except CheckError as exc:
        raise CheckError("CHK-RUN-INVALID", f"testbench.cir: {exc.message}") from exc
    if _sha256(deck) != manifest["testbench_sha256"]:
        raise CheckError("CHK-RUN-INVALID", "testbench.cir does not match the manifest hash")
    trace_bytes = read_regular_file(run_dir, "trace.dat")
    trace_sha256 = _sha256(trace_bytes)
    binding = UNBOUND
    if "trace_sha256" in manifest:
        if manifest["trace_sha256"] != trace_sha256:
            raise CheckError("CHK-RUN-INVALID", "trace.dat does not match the manifest trace_sha256")
        binding = "verified: manifest trace_sha256"
    return RunInput(manifest, _sha256(raw), parse_trace(trace_bytes), trace_sha256, binding)
