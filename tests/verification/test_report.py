# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from copy import deepcopy
from pathlib import Path

import pytest


def test_report_renders_without_original_inputs(verification_value,monkeypatch):
    from amsforge.verification.report import render_verification
    def no_read(*args,**kwargs):raise AssertionError('report reread an original input')
    monkeypatch.setattr(Path,'read_bytes',no_read)
    for format in ('text','markdown'):
        output=render_verification(verification_value,format=format)
        assert all(name in output for name in ('acquisition','frequency','phase','control','activity','recovered_data'))
        assert all(unit in output for unit in ('seconds','volts','ppm','bits'))
        assert 'Limit' in output and 'Revision' in output and 'sha256:' in output
        assert output==render_verification(verification_value,format=format)


def test_report_escapes_untrusted_markdown(verification_value):
    from amsforge.verification.report import render_verification
    value=deepcopy(verification_value)
    value['provenance']['execution']['openvaf']='tool | variant\n<script>'
    output=render_verification(value,format='markdown')
    assert '<script>' not in output
    assert 'tool \\| variant' in output


def test_report_rejects_unknown_format(verification_value):
    from amsforge.verification.report import render_verification
    with pytest.raises(ValueError,match='format'):render_verification(verification_value,format='html')


def test_failed_markdown_keeps_reasons_inside_one_table(verification_value):
    from amsforge.verification.compare import compare_cdr
    from amsforge.verification.model import ReferenceBundle
    from amsforge.verification.report import render_verification
    value=deepcopy(verification_value)
    control=value['dut_measurements']['control'];control['trajectory_volts'][175]+=1.0
    control['maximum_volts']=max(control['trajectory_volts'])
    reference=ReferenceBundle(value['provenance']['reference_policy'],(),{'measurements':value['reference_measurements']},{},())
    value['families']=compare_cdr(value['dut_measurements'],reference);value['status']='failed'
    output=render_verification(value,format='markdown')
    table=output[output.index('| Family'):].split('\n\n',1)[0].splitlines()
    assert all(line.startswith('| ') and line.endswith(' |') for line in table)
    assert 'Reason' in table[0]
    assert any('control/175' in row and 'Vctrl exceeds' in row for row in table)


@pytest.mark.parametrize('version',['1.0','1.1'])
def test_reports_show_legacy_unrecorded(verification_value,version):
    from amsforge.verification.report import render_verification
    value=deepcopy(verification_value);value['schema_version']=version
    if version=='1.0':value['provenance']['execution'].pop('ngspice_solver',None)
    for format in ('text','markdown'):
        assert 'Solver precision: unrecorded' in render_verification(value,format=format)
        assert 'External-input discontinuity: not recorded' in render_verification(value,format=format)
        assert 'Native thread policy: not recorded' in render_verification(value,format=format)
        assert 'Execution supervision: not recorded' in render_verification(value,format=format)


def test_recorded_discontinuity_does_not_override_failed_control(verification_value, discontinuity_evidence):
    from amsforge.verification.compare import compare_cdr
    from amsforge.verification.model import ReferenceBundle
    from amsforge.verification.report import render_verification
    value = deepcopy(verification_value)
    value['provenance']['execution']['ngspice_discontinuity_capability'] = discontinuity_evidence
    control = value['dut_measurements']['control']
    control['trajectory_volts'][175] += 1.0
    control['maximum_volts'] = max(control['trajectory_volts'])
    reference = ReferenceBundle(value['provenance']['reference_policy'], (), {'measurements': value['reference_measurements']}, {}, ())
    value['families'] = compare_cdr(value['dut_measurements'], reference)
    value['status'] = 'failed'
    for format in ('text', 'markdown'):
        output = render_verification(value, format=format)
        assert 'External-input discontinuity: external-discontinuity-v1' in output
        assert 'Status: failed' in output and 'Vctrl exceeds' in output


@pytest.mark.parametrize('format', ['text', 'markdown'])
def test_legacy_report_ignores_unvalidated_solver_metadata(verification_value, format):
    from amsforge.verification.report import render_verification
    value = deepcopy(verification_value)
    value['schema_version'] = '1.0'
    value['provenance']['execution']['ngspice_solver'] = {
        'mode': 'explicit',
        'requested_options': dict(reltol=1e-6, abstol=1e-12, vntol=1e-9),
        'observed_options': dict(reltol=1e-6, abstol=1e-12, vntol=1e-9),
    }
    output = render_verification(value, format=format)
    assert 'Solver precision: unrecorded' in output
    assert 'requested' not in output and 'observed' not in output
