# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
import json
from dataclasses import replace
import pytest
from amsforge.backends.ngspice.inspection_evidence import (
    InspectionCheck, InspectionReport, empty_identity, parse_inspection_report,
    serialize_inspection_report,
)


def report():
    return InspectionReport('1.0', '1.0', 'a'*64, 'pass', empty_identity(),
                            (InspectionCheck('library', True, 'pass', 'ok', (), ()),), ())


def test_report_roundtrip_is_canonical():
    raw = serialize_inspection_report(report())
    assert raw.endswith(b'\n')
    assert serialize_inspection_report(parse_inspection_report(raw)) == raw
    assert json.loads(raw)['qualified_mappings'] == []


@pytest.mark.parametrize('mutation', ['version', 'extra', 'duplicate', 'bool', 'digest', 'path', 'nested', 'mapping', 'status', 'prerequisite'])
def test_invalid_report_is_rejected(mutation):
    payload = json.loads(serialize_inspection_report(report()))
    if mutation == 'version': payload['schema_version'] = '2.0'
    elif mutation == 'extra': payload['extra'] = 1
    elif mutation == 'duplicate': payload['checks'] *= 2
    elif mutation == 'bool': payload['checks'][0]['required'] = 1
    elif mutation == 'digest': payload['policy_sha256'] = 'wrong'
    elif mutation == 'path': payload['checks'][0]['evidence'] = [['../escape', 'a'*64]]
    elif mutation == 'nested': payload['identity']['library'] = {'path': '/lib', 'sha256': 'a'*64, 'extra': 1}
    elif mutation == 'mapping': payload['qualified_mappings'] = ['adc']
    elif mutation == 'status': payload['checks'][0]['status'] = True
    else: payload['checks'][0]['prerequisites'] = ['missing']
    with pytest.raises(ValueError): parse_inspection_report(json.dumps(payload).encode())


@pytest.mark.parametrize('raw', [b'{"schema_version":"1.0","schema_version":"1.0"}', b'{"x":NaN}', b'{"x":Infinity}', b'[]', b'\xff', b' '* (8*1024*1024+1)])
def test_malformed_or_oversized_input(raw):
    with pytest.raises(ValueError): parse_inspection_report(raw)


def test_required_check_controls_overall_status():
    bad = replace(report(), checks=(InspectionCheck('library', True, 'fail', 'changed', (), ()),))
    with pytest.raises(ValueError): serialize_inspection_report(bad)
    optional = replace(report(), checks=report().checks + (InspectionCheck('optional', False, 'unavailable', 'missing', (), ()),))
    assert parse_inspection_report(serialize_inspection_report(optional)).status == 'pass'
