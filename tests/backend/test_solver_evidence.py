# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Native readings must substantiate the requested execution settings."""
import importlib
import pytest
from amsforge.backends.ngspice.solver_profile import NgspiceSolverPrecision

PRECISION=NgspiceSolverPrecision(1e-6,1e-12,1e-9)
LISTING=b'stdout reltol = 1e-6\nstdout abstol = 1e-12\nstdout vntol = 1e-9\n'


def parse(raw):
    return importlib.import_module('amsforge.backends.ngspice.solver_evidence').parse_solver_readback(raw, PRECISION)


def test_unique_native_values_match_requested():
    assert parse(LISTING) == dict(reltol=1e-6,abstol=1e-12,vntol=1e-9)


@pytest.mark.parametrize('raw', [LISTING.replace(b'1e-6',b'1e-3'),LISTING.replace(b'stdout vntol = 1e-9\n',b''),LISTING+LISTING,LISTING.replace(b'1e-9',b'NaN'),LISTING.replace(b'1e-9',b'1e-9 volts')])
def test_native_reading_is_missing_mismatched_or_ambiguous(raw):
    with pytest.raises(ValueError): parse(raw)


def test_pinned_native_listing_has_quantity_labels():
    raw=b'stdout abstol      (current) = 1e-12\nstdout vntol       (voltage) = 1e-09\nstdout reltol      (current) = 1e-06\n'
    assert parse(raw)==dict(reltol=1e-6,abstol=1e-12,vntol=1e-9)
    with pytest.raises(ValueError):parse(raw.replace(b'vntol       (voltage)',b'vntol       (current)'))
