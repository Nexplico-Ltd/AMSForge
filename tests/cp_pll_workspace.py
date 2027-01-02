# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Resolve frozen, user-provided CP-PLL models without acquiring source code."""
import hashlib
import json
import os
from pathlib import Path
from typing import Mapping

_SOURCE_VARIABLE = "AMSFORGE_CP_PLL_SOURCE_DIR"
_WORKER_VARIABLE = "AMSFORGE_NATIVE_COSIM_WORKER"
_EXPECTED_FILES = json.loads(
    (Path(__file__).parents[1] / "benchmarks/cp_pll/external_sources.json").read_text()
)["files"]
MISSING_SOURCE_REASON = "external CP-PLL sources are not configured"


def validate_source_directory(path: Path, expected_files: Mapping[str, str]) -> Path:
    """Accept only the recorded external bytes within the configured root."""
    try:
        root = Path(path).resolve(strict=True)
    except OSError as error:
        raise ValueError(f"CP-PLL source directory unavailable: {path}") from error
    if not root.is_dir():
        raise ValueError(f"CP-PLL source directory is not a directory: {root}")
    if ":" in str(root):
        raise ValueError("CP-PLL source directory must not contain a colon")
    for name, expected in expected_files.items():
        relative = Path(name)
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError(f"invalid CP-PLL source inventory path: {name}")
        source = root / relative
        try:
            resolved = source.resolve(strict=True)
        except OSError as error:
            raise ValueError(f"missing CP-PLL source: {name}") from error
        if not resolved.is_relative_to(root):
            raise ValueError(f"CP-PLL source escapes configured directory: {name}")
        if any(root.joinpath(*relative.parts[:index]).is_symlink()
               for index in range(1, len(relative.parts) + 1)):
            raise ValueError(f"CP-PLL source uses a symlink: {name}")
        if not source.is_file():
            raise ValueError(f"CP-PLL source is not a file: {name}")
        if hashlib.sha256(source.read_bytes()).hexdigest() != expected:
            raise ValueError(f"CP-PLL source hash mismatch: {name}")
    return root


def configured_source_directory() -> Path | None:
    value = os.environ.get(_SOURCE_VARIABLE)
    if value is None:
        return None
    if not value.strip():
        raise ValueError("CP-PLL source directory must not be empty")
    return validate_source_directory(Path(value), _EXPECTED_FILES)


def sources_for_tests() -> Path:
    """Skip absent optional input, but fail every explicit invalid input."""
    import pytest

    try:
        source = configured_source_directory()
    except ValueError as error:
        raise pytest.UsageError(str(error)) from error
    if source is None:
        if os.environ.get("AMSFORGE_REQUIRE_CP_PLL_CONTAINERS") == "1":
            raise pytest.UsageError("required CP-PLL benchmark requires AMSFORGE_CP_PLL_SOURCE_DIR")
        pytest.skip(MISSING_SOURCE_REASON)
    return source


def native_worker_for_tests() -> Path:
    """Return the worker of the default engine; configured sources without it are an error."""
    import pytest

    value = os.environ.get(_WORKER_VARIABLE)
    if not value:
        raise pytest.UsageError(
            f"CP-PLL acceptance runs the default native engine; set {_WORKER_VARIABLE} "
            "to a worker built by scripts.release.build_cosim_worker")
    worker = Path(value).resolve()
    if ":" in str(worker) or not worker.is_file() or not os.access(worker, os.X_OK):
        raise pytest.UsageError(f"{_WORKER_VARIABLE} is not a usable executable: {value}")
    return worker


def container_worker_arguments(worker: Path) -> list[str]:
    """Mount the host-built worker; the CI image contains only the Python package."""
    target = "/native-worker/amsforge-cosim-worker"
    return ["--volume", f"{worker}:{target}:ro", "--env", f"{_WORKER_VARIABLE}={target}"]


def container_source_mounts(source: Path) -> list[str]:
    """Overlay external inputs at the historical canonical container paths."""
    if ":" in str(source):
        raise ValueError("CP-PLL source directory must not contain a colon")
    mounts = []
    for name in ("upstream", "adapted"):
        mounts.extend(("--volume", f"{source / name}:/workspace/benchmarks/cp_pll/{name}:ro"))
    mounts.extend(("--volume", f"{source}:/external-cp-pll:ro"))
    return mounts
