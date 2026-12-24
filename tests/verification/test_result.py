# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from copy import deepcopy
import json
import math

import pytest

from amsforge.verification.jsonio import canonical_json


def test_measurement_accepts_only_bounded_cross_python_frequency_rounding(reference_copy):
    from amsforge.verification.reference import load_reference
    from amsforge.verification.result import _measurement

    reference = load_reference(reference_copy)
    measurement = deepcopy(reference.golden["measurements"])
    _measurement(measurement, reference.policy, "reference")

    steady = reference.policy["timing"]["steady_state_windows"]
    windows = measurement["windows"][-steady:]
    sequential_mean = sum(row["frequency_error_ppm"] for row in windows) / steady
    altered = deepcopy(measurement)
    altered["steady_state_frequency_error_ppm"] = sequential_mean + 5 * math.ulp(sequential_mean)
    with pytest.raises(ValueError, match="inconsistent steady frequency"):
        _measurement(altered, reference.policy, "reference")


@pytest.mark.parametrize('version', ['1.0', '1.1'])
@pytest.mark.parametrize('damage', [None, 'unknown', 'hash', 'null'])
def test_optional_discontinuity_result_validated(verification_value, discontinuity_evidence, version, damage):
    from amsforge.verification.result import validate_verification
    value = deepcopy(verification_value)
    value['schema_version'] = version
    block = discontinuity_evidence
    if damage == 'unknown': block['extra'] = True
    if damage == 'hash': block['library_sha256'] = 'd'*64
    if damage == 'null': block = None
    value['provenance']['execution']['ngspice_discontinuity_capability'] = block
    if damage is not None:
        with pytest.raises(ValueError, match='discontinuity'): validate_verification(value)
    else:
        assert validate_verification(value)['provenance']['execution']['ngspice_discontinuity_capability'] == block


def test_result_preserves_execution_and_verifier_identities(verification_value):
    from amsforge.verification.result import validate_verification
    result=validate_verification(verification_value)
    provenance=result['provenance']
    assert provenance['execution']['project_revision']=='a'*40
    assert provenance['verifier']['revision']!='a'*40
    assert provenance['execution']['ngspice_shared_library_sha256']=='c'*64
    assert provenance['run_artifacts']['inputs/source/vco.vams']
    assert provenance['reference_artifacts']['policy.json']
    assert result['status']=='passed'


def test_result_rejects_fabricated_thread_policy(verification_value):
    from amsforge.verification.result import validate_verification
    value = deepcopy(verification_value)
    value['provenance']['execution']['ngspice_thread_policy'] = {
        'schema_version': '1.0', 'command': 'set num_threads=1',
        'requested': 1, 'observed': 8,
        'setup_phase': 'before_osdi_and_circuit_load',
        'library_sha256': value['provenance']['execution']['ngspice_shared_library_sha256'],
        'omp_num_threads_environment': None,
    }
    with pytest.raises(ValueError, match='thread policy'):
        validate_verification(value)


def test_result_bytes_ignore_output_location(verification_value):
    from amsforge.verification.result import validate_verification
    encoded=canonical_json(validate_verification(verification_value))
    assert b'/mnt/' not in encoded and b'/tmp/' not in encoded
    assert b'source/vco.vams' in encoded
    assert encoded==canonical_json(validate_verification(json.loads(encoded)))


@pytest.mark.parametrize('damage',['overall','family','check','duplicate','missing','dimensions','null','schema','profile','provenance','units','measurement','activity'])
def test_result_rejects_structural_or_status_tampering(verification_value,damage):
    from amsforge.verification.result import validate_verification
    value=deepcopy(verification_value)
    if damage=='overall':value['status']='failed'
    elif damage=='family':value['families']['phase']['status']='failed'
    elif damage=='check':value['families']['phase']['checks'][0]['status']='failed'
    elif damage=='duplicate':value['families']['phase']['checks'].append(value['families']['phase']['checks'][0])
    elif damage=='missing':value['families'].pop('activity')
    elif damage=='dimensions':value['dut_measurements']['control']['trajectory_volts'].pop()
    elif damage=='null':value['families']['phase']['checks'][0]['dut']=None
    elif damage=='schema':value['schema_version']='2.0'
    elif damage=='profile':value['profile']='other'
    elif damage=='provenance':value['provenance']['execution'].pop('image_digest')
    elif damage=='units':value['dut_measurements']['units']['time']='ticks'
    elif damage=='activity':value['dut_measurements']['activity']['dn_high_seconds']+=1e-12
    else:value['dut_measurements']['recovered_data']['correct_fraction']=.5
    with pytest.raises(ValueError):validate_verification(value)


def test_result_rejects_policy_unbound_to_reference_hash(verification_value):
    from amsforge.verification.compare import compare_cdr
    from amsforge.verification.model import ReferenceBundle
    from amsforge.verification.result import validate_verification
    value=deepcopy(verification_value)
    value['provenance']['reference_policy']['comparison']['phase_peak_seconds']=1.0
    reference=ReferenceBundle(value['provenance']['reference_policy'],(),{'measurements':value['reference_measurements']},{},())
    value['families']=compare_cdr(value['dut_measurements'],reference)
    with pytest.raises(ValueError,match='policy'):validate_verification(value)


@pytest.mark.parametrize('damage',['native','strategy','source'])
def test_result_requires_complete_saved_native_and_input_evidence(verification_value,damage):
    from amsforge.verification.result import validate_verification
    value=deepcopy(verification_value)
    if damage=='native':value['provenance']['execution'].pop('ngspice_shared_library_sha256')
    elif damage=='strategy':value['provenance']['execution'].pop('analog_integral_strategy')
    else:value['provenance']['run_artifacts'].pop('inputs/source/vco.vams')
    with pytest.raises(ValueError):validate_verification(value)


@pytest.mark.parametrize('damage',['policy_json','capability'])
def test_result_rejects_wrong_provenance_types(verification_value,damage):
    from amsforge.verification.result import validate_verification
    value=deepcopy(verification_value)
    if damage=='policy_json':value['provenance']['reference_policy_json']=None
    else:value['provenance']['execution']['ngspice_storage_capability']='invalid'
    with pytest.raises(ValueError):validate_verification(value)


def test_result_11_unrecorded_has_no_fabricated_values(verification_value):
    assert verification_value['schema_version']=='1.1'
    assert verification_value['provenance']['execution']['ngspice_solver']=={'schema_version':'1.0','mode':'unrecorded'}
    assert 'solver_profile_json' not in verification_value['provenance']


def test_result_10_remains_valid(verification_value):
    from amsforge.verification.result import validate_verification
    legacy=deepcopy(verification_value);legacy['schema_version']='1.0'
    legacy['provenance']['execution'].pop('ngspice_solver',None)
    assert validate_verification(legacy)['status']=='passed'


@pytest.mark.parametrize('damage',[None,'profile','missing','observed','mode'])
def test_result_11_solver_profile_hash_bound(profiled_saved_run,damage):
    from amsforge.verification.inputs import load_cdr_run
    from amsforge.verification.reference import load_reference
    from amsforge.verification.identity import verifier_identity
    from amsforge.verification.measure import measure_cdr_run
    from amsforge.verification.compare import compare_cdr
    from amsforge.verification.result import build_verification,validate_verification
    from pathlib import Path
    reference=load_reference(Path(__file__).resolve().parents[2]/'benchmarks/cdr')
    run=load_cdr_run(profiled_saved_run,reference);measurements=measure_cdr_run(run,reference)
    value=build_verification(run,reference,measurements,compare_cdr(measurements,reference),verifier_identity())
    assert value['schema_version']=='1.1'
    if damage is None:
        assert value['provenance']['solver_profile_json']==(profiled_saved_run/'inputs/solver-profile.json').read_text()
        from amsforge.verification.report import render_verification
        for format in ('text','markdown'):
            text=render_verification(value,format=format)
            assert 'reltol (dimensionless): requested 1e-06, observed 1e-06' in text
            assert 'abstol (A)' in text and 'vntol (V)' in text
        return
    if damage=='profile':value['provenance']['solver_profile_json']='{}'
    elif damage=='missing':value['provenance']['run_artifacts'].pop('ngspice-runtime.cir')
    elif damage=='observed':value['provenance']['execution']['ngspice_solver']['observed_options']['vntol']=1e-8
    else:value['provenance']['execution']['ngspice_solver']['mode']='unrecorded'
    with pytest.raises(ValueError):validate_verification(value)


def test_crossing_evidence_survives_standalone_verification_and_report(saved_run):
    from tests.backend.crossing_evidence import evidence
    from amsforge.verification.inputs import load_cdr_run
    from amsforge.verification.reference import load_reference
    from amsforge.verification.identity import verifier_identity
    from amsforge.verification.measure import measure_cdr_run
    from amsforge.verification.compare import compare_cdr
    from amsforge.verification.result import build_verification
    from amsforge.verification.report import render_verification
    from pathlib import Path
    path=saved_run/'manifest.json';manifest=json.loads(path.read_text())
    manifest['ngspice_crossing_refinement']=evidence();path.write_text(json.dumps(manifest))
    reference=load_reference(Path(__file__).resolve().parents[2]/'benchmarks/cdr')
    run=load_cdr_run(saved_run,reference);measurements=measure_cdr_run(run,reference)
    value=build_verification(run,reference,measurements,compare_cdr(measurements,reference),verifier_identity())
    assert value['provenance']['execution']['ngspice_crossing_refinement']==evidence()
    for format in ('text', 'markdown'):
        assert 'native-bisection-before-accept-v1' in render_verification(value,format=format)


@pytest.mark.parametrize('damage', ['node', 'bridge', 'threshold'])
def test_standalone_cdr_crossing_inventory_cannot_claim_other_endpoints(verification_value, damage):
    from tests.backend.crossing_evidence import evidence
    from amsforge.verification.result import validate_verification
    value=deepcopy(verification_value);block=evidence()
    if damage=='node':block['endpoints'][0]['node']='phase'
    elif damage=='bridge':block['endpoints'][0]['bridge_id']='sliced_bit'
    else:block['endpoints'][0]['threshold_volts']=1.
    value['provenance']['execution']['ngspice_crossing_refinement']=block
    with pytest.raises(ValueError, match='crossing'):validate_verification(value)
