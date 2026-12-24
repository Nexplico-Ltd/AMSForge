# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Independent RC oracle and mandatory compiled-OSDI precision qualification."""
from fractions import Fraction
import importlib
import math
from pathlib import Path
import pytest
from amsforge.backends.ngspice.solver_profile import NgspiceSolverPrecision


def probe():
    return importlib.import_module('tests.backend.cdr_solver_probe')


def test_rc_oracle_single_pulse_and_release():
    value=probe().rc_value(0.0,2e-5,Fraction(1,10**10))
    assert abs(value-2.0*(1-math.exp(-.001)))<=1e-15
    assert probe().rc_value(0.0,-2e-5,Fraction(1,10**10))==-value
    assert probe().rc_value(value,0.0,Fraction(1,10**9))==value*math.exp(-.01)
    assert probe().rc_value(0.,2e-5,Fraction(1,10**20))>0


def test_rc_oracle_exact_pulse_clipping():
    changes=((Fraction(0),0.),(Fraction(1,10**10),2e-5),(Fraction(2,10**10),0.))
    assert probe().oracle_at(Fraction(1,10**10),changes)==0
    assert abs(probe().oracle_at(Fraction(2,10**10),changes)-.001999000333249956)<=1e-15
    assert probe().oracle_at(Fraction(3,10**10),changes)<probe().oracle_at(Fraction(2,10**10),changes)


@pytest.mark.parametrize('values',[(1e-6,1e-12,1e-9),(5e-7,5e-13,5e-10)])
def test_compiled_cdr_pulses_match_analytic_rc(tmp_path,values):
    from .cdr_vco_probe import require_tools
    require_tools()
    result=probe().run_pulse_probe(tmp_path,NgspiceSolverPrecision(*values))
    assert result['max_absolute_error_volts']<=1e-6
    assert result['samples']>100
    assert result['observed_options']==dict(zip(('reltol','abstol','vntol'),values))
    assert result['cases']==['up','dn','both','overlap','release','repeated_pause']
    assert result['initial_control_volts']==0
    assert (tmp_path/'ngspice-runtime.cir').is_file()
    assert (tmp_path/'ngspice-solver-options.txt').is_file()
