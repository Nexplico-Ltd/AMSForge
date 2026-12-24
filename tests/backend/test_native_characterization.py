# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Model availability is distinct from semantic qualification."""
from dataclasses import replace

from amsforge.backends.ngspice.native_capability import characterize_probe, probe_decks, qualified_mappings
from amsforge.backends.ngspice.native_evidence import ProbeResult
from tests.backend.test_native_capability import evidence, installed


def test_threshold_equality_mismatch_is_failure():
    probe = ProbeResult('adc_equal', 'pass', ('model-loaded',), (), ())
    result = characterize_probe(probe, 'stdout 0.000000000e+00    0s\n', ())
    assert result.status == 'fail'
    assert 'initial-threshold-equality' in result.reasons[0]


def test_schmitt_high_history_must_retain_one():
    probe = ProbeResult('adc_high_history', 'pass', ('model-loaded',), (), ())
    result = characterize_probe(probe, 'stdout 0.000000000e+00    1s\nstdout 1.000000000e-09    0s\n', ())
    assert result.status == 'fail'
    assert 'hysteresis-retention' in result.reasons[0]


def test_zero_delay_default_is_observed_not_presumed():
    probe = ProbeResult('adc_delay_default', 'pass', ('model-loaded',), (), ())
    result = characterize_probe(probe, 'stdout 0.000000000e+00    0s\nstdout 2.000000000e-09    1s\n', ())
    assert result.status == 'fail'
    assert 'propagation-delay' in result.reasons[0]


def test_negative_dac_uses_native_callback_vector_name():
    probe = ProbeResult('dac_negative', 'pass', ('model-loaded',), (), ())
    result = characterize_probe(probe, 'stdout 0.000000000e+00    1s\n',
        ({'time': 0.0, 'values': {'out': -1.8}},))
    assert result.status == 'pass'
    assert 'negative-voltage-map' in result.obligations


def test_current_dac_probe_uses_vector_port_syntax():
    assert 'Adac [bit] %i[out] model' in probe_decks()['dac_current']


def test_missing_ordering_evidence_disqualifies_edge_mapping(installed):
    report = replace(evidence(installed), probes=(ProbeResult('dff_available', 'pass',
        ('model-loaded', 'zero-delay'), (), ()),), observation_fields=('printed-event-time', 'binary-or-U-value'))
    assert 'posedge_capture' not in qualified_mappings(report)


def test_positive_minimum_delay_disqualifies_zero_delay_mapping(installed):
    report = replace(evidence(installed), probes=(ProbeResult('dff_available', 'fail',
        (), (), ('positive delay required',)),))
    assert not qualified_mappings(report)


def test_initial_unknown_differs_from_uninitialized_integer(installed):
    report = replace(evidence(installed), probes=(ProbeResult('dff_available', 'pass',
        ('model-loaded',), (), ()),))
    assert 'posedge_constant' not in qualified_mappings(report)


def test_repeated_same_value_assignment_requires_dispatch_evidence(installed):
    report = replace(evidence(installed), observation_fields=('printed-event-time', 'binary-or-U-value'))
    assert not qualified_mappings(report)


def test_printed_eprint_time_does_not_certify_exact_time(installed):
    report = replace(evidence(installed), probes=(ProbeResult('adc_equal', 'pass',
        ('initial-threshold-equality',), (), ()),))
    assert 'a2d_binary' not in qualified_mappings(report)
