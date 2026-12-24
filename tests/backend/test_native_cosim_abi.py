# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Required qualification uses the installed pinned patched C header and Rust toolchain."""
import os
from pathlib import Path
import subprocess
import sys
import unicodedata
import pytest


@pytest.fixture(scope="module")
def pinned_native_environment():
    header = Path(os.environ.get('AMSFORGE_NGSPICE_INCLUDE', '/opt/amsforge/tools/ngspice-storage/include'))
    if not (header / 'ngspice/sharedspice.h').is_file():
        if os.environ.get('AMSFORGE_REQUIRE_NATIVE_COSIM_ABI') == '1':
            pytest.fail('Required installed patched ngspice header is missing.')
        pytest.skip('Pinned native header is not installed in this host environment.')
    for tool in ('rustc', 'cargo'):
        version = subprocess.check_output([tool, '--version'], text=True)
        assert version.split()[1] == '1.75.0', version
    assert sys.version_info[:3] == (3, 12, 3)
    assert unicodedata.unidata_version == '15.0.0'


def test_pinned_native_callback_abi(pinned_native_environment):
    root = Path(__file__).resolve().parents[2]
    result = subprocess.run(['cargo', 'test', '--manifest-path', str(root / 'native/cosim-worker/Cargo.toml'),
        '--locked', '--offline', '--test', 'ffi'], text=True, capture_output=True, timeout=90)
    assert result.returncode == 0, result.stdout + result.stderr


def test_native_casefold_table_matches_pinned_reference(pinned_native_environment):
    rows = [
        '// Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.',
        '// Generated from CPython 3.12.3 str.casefold; Unicode 15.0.0. See UNICODE-NOTICE.',
        'pub fn fold(text: &str) -> String {',
        '    let mut out = String::new();',
        '    for ch in text.chars() {',
        '        match ch as u32 {',
    ]
    for codepoint in range(0x110000):
        if 0xd800 <= codepoint <= 0xdfff:
            continue
        char = chr(codepoint)
        if char.casefold() != char:
            encoded = ''.join('\\u{%x}' % ord(c) for c in char.casefold())
            rows.append('            0x%x => out.push_str("%s"),' % (codepoint, encoded))
    rows.extend(['            _ => out.push(ch),', '        }', '    }', '    out', '}'])
    source = Path(__file__).resolve().parents[2] / 'native/cosim-worker/src/ngspice/casefold.rs'
    assert source.read_text() == '\n'.join(rows) + '\n'
