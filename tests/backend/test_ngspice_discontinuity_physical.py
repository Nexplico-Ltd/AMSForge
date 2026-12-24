# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Mandatory compiled pump/filter discontinuity and phase-continuity gate."""
import importlib
import os
from pathlib import Path
import pytest
from amsforge.backends.ngspice.solver_profile import NgspiceSolverPrecision
from tests.backend.cdr_vco_probe import require_tools


@pytest.mark.parametrize('values', [(1e-6,1e-12,1e-9), (5e-7,5e-13,5e-10)])
def test_compiled_a2d_and_forced_discontinuities_match_rc(tmp_path, values):
    require_tools()
    probe = importlib.import_module('tests.backend.ngspice_discontinuity_probe')
    result = probe.run_discontinuity_probe(tmp_path, library_path=Path(os.environ['AMSFORGE_NGSPICE_SHARED_LIBRARY']),
                                         precision=NgspiceSolverPrecision(*values))
    assert len(result['cases']) == 4
    for case in result['cases']:
        assert case['max_rc_error_volts'] <= 1e-6
        assert case['max_phase_error_cycles'] <= 1e-6
        assert case['cached_state_unchanged']
        assert abs(case['first_post_update']['actual']-case['first_post_update']['first_order']) <= 1e-12
        assert case['observed_options'] == dict(zip(('reltol','abstol','vntol'), values))


def test_legacy_a2d_half_response_is_retained(tmp_path):
    require_tools()
    legacy = os.environ.get('AMSFORGE_NGSPICE_LEGACY_LIBRARY')
    if not legacy:
        pytest.skip('legacy library selected only for negative characterization')
    probe = importlib.import_module('tests.backend.ngspice_discontinuity_probe')
    result = probe.run_discontinuity_probe(tmp_path, library_path=Path(legacy),
        precision=NgspiceSolverPrecision(1e-6,1e-12,1e-9), legacy=True)
    assert result['cases'][0]['max_rc_error_volts'] > 1e-6
    first = result['cases'][0]['first_post_update']
    assert .49 < first['actual']/first['expected'] < .51
