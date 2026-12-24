# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Compilation-unit entrypoint sharing preparation, ASTs, and diagnostics."""
from dataclasses import dataclass
from amsforge.frontend.diagnostics import Diagnostic
from amsforge.frontend.parser import _parse_syntax
from amsforge.frontend.syntax import SyntaxModule


@dataclass(frozen=True, slots=True)
class CompilationUnitResult:
    modules: tuple[SyntaxModule, ...]
    diagnostics: tuple[Diagnostic, ...]


def parse_compilation_unit(text: str, path: str) -> CompilationUnitResult:
    parsed = _parse_syntax(text, path, "compilation_unit")
    return CompilationUnitResult(parsed.module if parsed.module is not None else (), parsed.diagnostics)
