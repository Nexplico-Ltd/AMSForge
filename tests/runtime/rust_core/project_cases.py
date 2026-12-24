# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Source-built project inputs and differential event capture."""
from pathlib import Path
from amsforge.ir.model import IRModule
from tests.ir.test_project_ir import build
from .reference import capture_python, capture_native


def project_module(tmp_path: Path, source: str) -> IRModule:
    return build(tmp_path, source)


def assert_project_parity(tmp_path, source, horizons=(0, 1, 4), **limits) -> dict:
    module = project_module(tmp_path, source)
    result, _ = capture_native(module, horizons, **limits)
    assert result == capture_python(module, horizons)
    return result
