# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from dataclasses import replace
from fractions import Fraction
import pytest


def test_observation_round_trip_retains_exact_time_and_missing_phase():
    from amsforge.probes.recording.model import Observation
    from amsforge.probes.recording.codec import encode_observation, decode_observation
    row = Observation(0, 'sig_'+'a'*64, 'event_value', 'event_commit', 'real', True,
                      -0.0, physical_time=Fraction(1,3), delta=2, phase='active', source_sequence=5)
    encoded = encode_observation(row)
    assert decode_observation(encoded) == row
    assert decode_observation(encoded).value.hex() == '-0x0.0p+0'
    null = replace(row, acquisition='initial', initialized=False, value=None, phase=None, delta=None)
    assert decode_observation(encode_observation(null)).phase is None
    assert decode_observation(encode_observation(null)).initialized is False


@pytest.mark.parametrize('change', [
    {'value': float('nan')}, {'initialized': False}, {'sequence': True},
    {'delta': -1}, {'native_time_hex': 'NaN'}, {'requested_time': Fraction(-1)},
    {'value_type': 'integer', 'value': 0.5}, {'phase': 'imaginary'},
])
def test_record_codec_rejects_contradictions(change):
    from amsforge.probes.recording.model import Observation, RecordingError
    from amsforge.probes.recording.codec import encode_observation
    row = Observation(0, 'sig_'+'a'*64, 'event_value', 'event_commit', 'real', True, 1.0, tick=0)
    with pytest.raises(RecordingError):
        encode_observation(replace(row, **change))
