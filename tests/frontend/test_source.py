# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from amsforge.frontend.source import SourcePosition, SourceSpan


def test_source_span_serializes_with_one_based_lines_and_columns():
    span = SourceSpan(
        path="model.vams",
        start=SourcePosition(offset=7, line=2, column=3),
        end=SourcePosition(offset=11, line=2, column=7),
    )

    assert span.to_dict() == {
        "file": "model.vams",
        "start_offset": 7,
        "start_line": 2,
        "start_column": 3,
        "end_offset": 11,
        "end_line": 2,
        "end_column": 7,
    }
