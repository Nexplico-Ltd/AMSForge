# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Native ngspice policy and foreground resume for a supervised child."""

import hashlib
import os
from pathlib import Path
import re
import stat

from amsforge.runtime.cosim_contracts import CosimError
from .cosim_adapter import NgspiceAnalogAdapter
from .shared import NgspiceSharedLibrary


_THREAD_LINE = re.compile(r"^\s*(?:stdout\s+)?num_threads\s+([0-9]+)\s*$", re.IGNORECASE)
_DIGEST = re.compile(r"[0-9a-f]{64}")


def set_single_thread_policy(library: NgspiceSharedLibrary,
                             library_sha256: str) -> dict[str, object]:
    """Set and verify ngspice's own thread count before loading a circuit."""
    if not isinstance(library_sha256, str) or not _DIGEST.fullmatch(library_sha256):
        raise CosimError("invalid ngspice library digest for thread policy")
    try:
        library.command("set num_threads=1")
        lines = library.command_messages("set")
    except Exception as exc:
        raise CosimError(f"ngspice thread policy command failed: {exc}") from exc
    if not isinstance(lines, tuple) or any(not isinstance(line, str) for line in lines):
        raise CosimError("ngspice thread policy readback is malformed")
    values = [match.group(1) for line in lines
              if (match := _THREAD_LINE.fullmatch(line)) is not None]
    if values != ["1"]:
        raise CosimError("ngspice thread policy readback requires exactly one num_threads=1")
    return {
        "schema_version": "1.0",
        "command": "set num_threads=1",
        "requested": 1,
        "observed": 1,
        "setup_phase": "before_osdi_and_circuit_load",
        "library_sha256": library_sha256,
        "omp_num_threads_environment": os.environ.get("OMP_NUM_THREADS"),
    }


class SupervisedNgspiceAdapter(NgspiceAnalogAdapter):
    """Run foreground ngspice only while a supervisor owns this worker."""

    def __init__(self, *args, supervisor_fd: int, **kwargs) -> None:
        if type(supervisor_fd) is not int or supervisor_fd < 0:
            raise ValueError("supervisor_fd must be a live pipe descriptor")
        try:
            mode = os.fstat(supervisor_fd).st_mode
        except OSError as exc:
            raise ValueError("supervisor_fd must be a live pipe descriptor") from exc
        if not stat.S_ISFIFO(mode):
            raise ValueError("supervisor_fd must be a live pipe descriptor")
        self._supervisor_fd = supervisor_fd
        self._thread_policy_evidence: dict[str, object] | None = None
        super().__init__(*args, **kwargs)

    @property
    def thread_policy_evidence(self) -> dict[str, object] | None:
        return dict(self._thread_policy_evidence) if self._thread_policy_evidence else None

    def _configure_native_before_load(self) -> None:
        path = Path(self._library.library_path)
        try:
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
        except OSError as exc:
            raise CosimError(f"cannot hash ngspice library for thread policy: {exc}") from exc
        self._thread_policy_evidence = set_single_thread_policy(self._library, digest)

    def _resume_until_stopped(self) -> None:
        self._library.command("resume")
        self._library.clear_command_history()
