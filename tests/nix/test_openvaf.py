# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Nix derivation for the pinned, patched OpenVAF 23.5.0 compiler."""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
NIX = shutil.which('nix') or str(Path.home() / '.nix-profile/bin/nix')
pytestmark = pytest.mark.skipif(not Path(NIX).exists() or not Path('/nix').is_mount(),
                                reason='nix with /nix mount is required')
RESISTOR = '''`include "disciplines.vams"
module res(p, n);
  inout p, n; electrical p, n;
  parameter real r = 1k;
  analog V(p, n) <+ r * I(p, n);
endmodule
'''


@pytest.fixture(scope='module')
def prefix():
    result = subprocess.run([NIX, 'build', f'{ROOT}#openvaf', '--no-link', '--print-out-paths',
                             '--no-write-lock-file'], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr[-3000:]
    return Path(result.stdout.strip().splitlines()[-1]) / 'opt/amsforge/tools/openvaf'


def test_version_is_pinned(prefix):
    version = subprocess.run([prefix / 'bin/openvaf', '--version'], capture_output=True, text=True, check=True)
    assert version.stdout.strip() == 'openvaf 23.5.0'


def test_compiles_verilog_a_to_osdi(prefix, tmp_path):
    (tmp_path / 'res.va').write_text(RESISTOR)
    result = subprocess.run([prefix / 'bin/openvaf', 'res.va', '-o', 'res.osdi'], cwd=tmp_path,
                            capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr
    assert (tmp_path / 'res.osdi').stat().st_size > 0


def test_call_equality_regression_log_is_retained(prefix):
    log = (prefix / 'share/gvn-tests.log').read_text()
    assert re.findall(r'^test result: (.+)$', log, re.MULTILINE)[0].startswith('ok. 6 passed; 0 failed;')
    for name in ('LICENSE', 'Cargo.lock', 'openvaf-clang.patch', 'openvaf-gvn-call-equality.patch',
                 'openvaf-idt-initial-condition.patch'):
        assert (prefix / 'share' / name).is_file()


def test_idtmod_keeps_initial_condition_and_wraps(prefix, tmp_path):
    model = tmp_path / 'ph.va'
    model.write_text('''`include "disciplines.vams"
module ph(out, ref);
  inout out, ref; electrical out, ref;
  parameter real f = 1.0e9;
  real phase;
  analog begin
    phase = idtmod(f, 0.6, 1.0);
    V(out, ref) <+ phase;
  end
endmodule
''')
    subprocess.run([prefix / 'bin/openvaf', 'ph.va', '-o', 'ph.osdi'], cwd=tmp_path, check=True,
                   capture_output=True)
    (tmp_path / 'ph.cir').write_text(
        'phase\n.model m ph\nN1 o 0 m\n.control\npre_osdi ph.osdi\ntran 5p 3n\nwrdata ph.dat v(o)\n.endc\n.end\n')
    ngspice = shutil.which('ngspice') or subprocess.run(
        [NIX, 'build', f'{ROOT}#ngspice-baseline', '--no-link', '--print-out-paths', '--no-write-lock-file'],
        capture_output=True, text=True, check=True).stdout.strip() + '/opt/amsforge/tools/ngspice-baseline/bin/ngspice'
    run = subprocess.run([ngspice, '-b', 'ph.cir'], cwd=tmp_path, capture_output=True, text=True, check=False)
    assert run.returncode == 0, run.stdout + run.stderr
    rows = [tuple(float(x) for x in line.split()) for line in (tmp_path / 'ph.dat').read_text().splitlines()]
    values = [r[-1] for r in rows]
    assert abs(values[1] - 0.6) < 1e-3          # starts at ic, not at 0
    assert all(-1e-9 <= v < 1.0 + 1e-9 for v in values)   # wrapped into [0, 1)
    wraps = sum(1 for a, b in zip(values, values[1:]) if b < a - 0.5)
    assert wraps == 3                           # 0.6 + f*3ns = 3.6 cycles -> 3 wraps
