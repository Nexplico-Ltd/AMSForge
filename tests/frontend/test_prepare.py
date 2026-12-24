# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from pathlib import Path

import pytest

from amsforge.frontend.parser import parse_source, parse_text
from amsforge.frontend.prepare import HEADER_PROFILE_VERSION, prepare_source

BODY = 'module m(out); output out; electrical out; analog begin I(out)<+1; end endmodule'


@pytest.mark.parametrize('ending', ['\n', '\r\n'])
def test_builtin_headers_preserve_source_positions(ending):
    source = ending.join(['// naïve comment', '`include "disciplines.vams" // standard',
                          '`include "constants.vams" /* unused */', BODY])
    prepared = prepare_source(source, 'headers.vams')
    assert HEADER_PROFILE_VERSION == '1'
    assert not prepared.diagnostics
    assert len(prepared.text) == len(source)
    assert [i for i, c in enumerate(prepared.text) if c in '\r\n'] == [
        i for i, c in enumerate(source) if c in '\r\n']
    parsed = parse_text(source, 'headers.vams')
    assert not parsed.diagnostics
    statement = parsed.module.processes[0].statements[0]
    assert statement.span.start.offset == source.index('I(out)')
    assert statement.span.start.line == 4
    assert statement.span.path == 'headers.vams'


@pytest.mark.parametrize('directive', [
    '`include "other.vams"', '`include "./disciplines.vams"',
    '`include <disciplines.vams>', '`include "constants.vams" junk',
    '`define N 1', '`ifdef N', '`N', '`include',
])
def test_unsupported_directives_are_source_located(directive):
    result = parse_text('// comment\n' + directive + '\n' + BODY, 'bad.vams')
    assert result.module is None
    assert result.diagnostics
    assert result.diagnostics[0].span.start.line == 2
    assert result.diagnostics[0].span.start.offset == 11


def test_module_local_include_is_rejected():
    result = parse_text('module m;\n`include "disciplines.vams"\nendmodule', 'local.vams')
    assert result.diagnostics


def test_comment_and_string_directive_text_is_not_interpreted():
    source = '/*\n`ifdef FAKE\n*/\n// `N\n' + '"escaped \\" `include other"'
    assert prepare_source(source, 'quoted.vams').text == source
    assert not prepare_source(source, 'quoted.vams').diagnostics


def test_repeated_headers_and_multiline_comments_are_idempotent():
    source = '`include "disciplines.vams"\n/* a\n`N\n*/\n`include "disciplines.vams"\n' + BODY
    assert not parse_text(source, 'repeat.vams').diagnostics


def test_reserved_profile_ignores_local_header_file(tmp_path):
    source = '`include "disciplines.vams"\n' + BODY
    (tmp_path / 'disciplines.vams').write_text('not a standard header')
    path = tmp_path / 'source.vams'
    path.write_text(source)
    assert parse_source(path) == parse_text(source, str(path))
    assert not parse_source(path).diagnostics


def test_file_and_text_paths_preserve_crlf_offsets(tmp_path):
    text='`include "disciplines.vams"\r\n'+BODY+'\r\n'
    path=tmp_path/'crlf.vams';path.write_bytes(text.encode())
    assert parse_source(path)==parse_text(text,str(path))
