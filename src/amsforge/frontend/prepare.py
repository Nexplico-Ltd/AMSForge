# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Position-preserving recognition of the reserved standard-header profile."""
from __future__ import annotations

from dataclasses import dataclass
import re

from amsforge.frontend.diagnostics import Diagnostic, DiagnosticCategory, Severity, SupportStatus
from amsforge.frontend.source import SourcePosition, SourceSpan

HEADER_PROFILE_VERSION = '1'
_HEADERS = frozenset({'disciplines.vams', 'constants.vams'})


@dataclass(frozen=True, slots=True)
class PreparedSource:
    text: str
    diagnostics: tuple[Diagnostic, ...]


def prepare_source(text: str, path: str) -> PreparedSource:
    """Select built-in headers without reading files or expanding macros."""
    chars = list(text)
    index = 0
    depth = 0
    while index < len(text):
        if text.startswith('//', index):
            end = text.find('\n', index)
            index = len(text) if end < 0 else end
        elif text.startswith('/*', index):
            end = text.find('*/', index + 2)
            index = len(text) if end < 0 else end + 2
        elif text[index] == '"':
            index += 1
            while index < len(text):
                if text[index] == '\\':
                    index += 2
                elif text[index] == '"':
                    index += 1
                    break
                else:
                    index += 1
        elif text[index] == '`':
            start = index
            line_start = text.rfind('\n', 0, start) + 1
            match = re.match(r'`include[ \t]+"([^"\r\n]+)"', text[start:])
            valid = depth == 0 and not text[line_start:start].strip() and match is not None
            if match:
                valid = valid and match[1] in _HEADERS
                index = start + match.end()
                # Allow trailing comments, including a block spanning lines.
                while index < len(text) and text[index] not in '\r\n':
                    if text[index] in ' \t':
                        index += 1
                    elif text.startswith('//', index):
                        end = text.find('\n', index)
                        index = len(text) if end < 0 else end
                    elif text.startswith('/*', index):
                        end = text.find('*/', index + 2)
                        if end < 0:
                            valid = False
                            break
                        index = end + 2
                    else:
                        valid = False
                        break
            if not valid:
                line = text.count('\n', 0, start) + 1
                pos = SourcePosition(start, line, start - line_start + 1)
                span = SourceSpan(path, pos, pos)
                diagnostic = Diagnostic(
                    'AF1004', Severity.ERROR, DiagnosticCategory.SYNTAX,
                    'unsupported preprocessor directive or macro; only top-level reserved standard headers are supported',
                    span, 'preprocessor', SupportStatus.UNSUPPORTED,
                )
                return PreparedSource(text, (diagnostic,))
            for offset in range(start, index):
                if chars[offset] not in '\r\n':
                    chars[offset] = ' '
        elif text[index].isalpha() or text[index] in '_$':
            match = re.match(r'[A-Za-z_$][A-Za-z0-9_$]*', text[index:])
            if match:
                if match[0] == 'module':
                    depth += 1
                elif match[0] == 'endmodule':
                    depth = max(0, depth - 1)
                index += match.end()
            else:
                index += 1
        else:
            index += 1
    return PreparedSource(''.join(chars), ())
