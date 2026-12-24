# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Optional saved crossing evidence is strict and bound to captured endpoints."""
from copy import deepcopy
import pytest
from tests.backend.crossing_evidence import evidence
from amsforge.verification.execution_evidence import validate_execution_evidence


@pytest.mark.parametrize('damage', ['null', 'unknown', 'strategy', 'resolution', 'bool-resolution',
    'empty', 'duplicate', 'unknown-endpoint', 'bool-threshold', 'nonfinite', 'negative-hysteresis',
    'direction', 'capability', 'digest'])
def test_recorded_crossing_evidence_rejects_tampering(damage):
    block=evidence()
    if damage=='null':block=None
    elif damage=='unknown':block['extra']=True
    elif damage=='strategy':block['strategy']='timestamp-backdating'
    elif damage=='resolution':block['resolution_seconds']['denominator']=10**15
    elif damage=='bool-resolution':block['resolution_seconds']['numerator']=True
    elif damage=='empty':block['endpoints']=[]
    elif damage=='duplicate':block['endpoints']*=2
    elif damage=='unknown-endpoint':block['endpoints'][0]['extra']=True
    elif damage=='bool-threshold':block['endpoints'][0]['threshold_volts']=True
    elif damage=='nonfinite':block['endpoints'][0]['threshold_volts']=float('nan')
    elif damage=='negative-hysteresis':block['endpoints'][0]['hysteresis_volts']=-1.
    elif damage=='direction':block['endpoints'][0]['edge_direction']='either'
    elif damage=='capability':block['capability']['crossing_patch_sha256']='d'*64
    else:block['capability']['library_sha256']='d'*64
    with pytest.raises(ValueError, match='crossing'):
        validate_execution_evidence({'ngspice_shared_library_sha256':'c'*64,
                                     'ngspice_crossing_refinement':block})


def test_legacy_and_valid_crossing_evidence_validate_offline():
    validate_execution_evidence({'ngspice_shared_library_sha256':'c'*64})
    validate_execution_evidence({'ngspice_shared_library_sha256':'c'*64,
                                'ngspice_crossing_refinement':evidence()})
