# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]/'benchmarks/cdr'


def load(path):
    from amsforge.verification.reference import load_reference
    return load_reference(path)


def test_product_frozen_checks_match_independent_verifier():
    from benchmarks.cdr.reference.generate import verify_frozen
    bundle = load(ROOT)
    assert bundle.provenance == verify_frozen(ROOT)
    assert bundle.policy['comparison']['recovered_bit_errors'] == 0
    assert len(bundle.stimulus) == 4096
    assert {a.name for a in bundle.artifacts} >= {'reference/provenance.json','bridges.json','testbench.cir','measure.py'}


@pytest.mark.parametrize('name', ['policy.json','source/vco.vams','reference/golden/nominal.json',
                                'reference/convergence.json','reference/analog.py'])
def test_reference_rejects_frozen_modifications(reference_copy, name):
    target = reference_copy/name
    target.write_bytes(target.read_bytes()+b' ')
    with pytest.raises(ValueError, match='hash'):
        load(reference_copy)


@pytest.mark.parametrize('content', [b'{"x":1,"x":2}', b'{"x":NaN}', b'{"x":1e999}', b'\xff'])
def test_strict_json_rejects_ambiguous_or_nonfinite_values(content):
    from amsforge.verification.jsonio import strict_json
    with pytest.raises(ValueError):
        strict_json(content, 'test')


def test_reference_rejects_unknown_schema(reference_copy):
    path=reference_copy/'reference/provenance.json'
    data=json.loads(path.read_bytes());data['schema_version']='999';path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match='schema'):
        load(reference_copy)


def test_approved_reference_repair_loads_without_claiming_original_pre_dut_order(reference_copy):
    path = reference_copy/'reference/provenance.json'
    data = json.loads(path.read_bytes())
    data.update(generated_before_dut_cdr=False, generated_before_qualification=True,
                generation_context='approved_reference_repair')
    path.write_text(json.dumps(data))
    assert load(reference_copy).provenance['generated_before_dut_cdr'] is False


@pytest.mark.parametrize('damage', ['missing_qualification', 'unknown_context'])
def test_reference_repair_requires_explicit_independent_generation_evidence(reference_copy, damage):
    path = reference_copy/'reference/provenance.json'
    data = json.loads(path.read_bytes())
    data.update(generated_before_dut_cdr=False, generated_before_qualification=True,
                generation_context='approved_reference_repair')
    if damage == 'missing_qualification':
        data.pop('generated_before_qualification')
    else:
        data['generation_context'] = 'unknown'
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match='independent'):
        load(reference_copy)
