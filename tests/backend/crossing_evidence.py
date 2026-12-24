# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Synthetic native provenance for adapter and offline boundary tests."""
from copy import deepcopy
from amsforge.backends.ngspice.crossing import _IDENTITY


def capability(digest='c'*64):
    return {**deepcopy(_IDENTITY), 'library_sha256': digest, 'manifest_sha256': 'b'*64}


def evidence(digest='c'*64, *, bridge_id='recovered_clock', node='clock_voltage', hysteresis=0.):
    return {'schema_version': '1.0', 'strategy': 'native-bisection-before-accept-v1',
        'resolution_seconds': {'numerator': 1, 'denominator': 10**16},
        'endpoints': [{'bridge_id': bridge_id, 'node': node, 'threshold_volts': .9,
                      'hysteresis_volts': hysteresis, 'edge_direction': 'both'}],
        'capability': capability(digest)}
