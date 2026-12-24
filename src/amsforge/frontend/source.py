# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class SourcePosition:
    offset: int
    line: int
    column: int


@dataclass(frozen=True, slots=True)
class SourceSpan:
    path: str
    start: SourcePosition
    end: SourcePosition

    def to_dict(self) -> dict[str, int | str]:
        return {
            "file": self.path,
            "start_offset": self.start.offset,
            "start_line": self.start.line,
            "start_column": self.start.column,
            "end_offset": self.end.offset,
            "end_line": self.end.line,
            "end_column": self.end.column,
        }
