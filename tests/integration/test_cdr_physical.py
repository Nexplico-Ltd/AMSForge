# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Physical CDR gate: tool failure never counts as execution acceptance."""
import json
import math
import hashlib
from collections import Counter
from fractions import Fraction
import os
from pathlib import Path
import shutil
import pytest
from amsforge.cli import main
from benchmarks.cdr.reference.generate import verify_frozen
from tests.integration.cdr_precision_qualification import run_measured_simulation,compare_precision,write_precision_summary
from amsforge.verification.inputs import load_cdr_run
from amsforge.verification.reference import load_reference


def test_cdr_physical_correlates_through_public_cli(tmp_path):
    if shutil.which('openvaf') is None:
        if os.environ.get('AMSFORGE_REQUIRE_NGSPICE_COSIM')=='1':
            pytest.fail('required OpenVAF compiler is unavailable')
        pytest.skip('OpenVAF compiler is unavailable')
    root=Path(__file__).resolve().parents[2]/'benchmarks/cdr'
    verify_frozen(root)
    outputs=[]; summaries=[]; verifications=[]
    profiles=('solver-nominal.json','solver-nominal.json','solver-refined.json')
    for attempt,profile in enumerate(profiles):
        output=tmp_path/f'cdr-physical-{attempt}'
        try:
            measurement=run_measured_simulation(['--project',str(root/'project.json'),
                '--bridges',str(root/'bridges.json'),'--testbench',str(root/'testbench.cir'),
                '--solver-profile',str(root/'execution'/profile),
                '--until-tick','4096000000','--output-dir',str(output)],tmp_path/f'measurement-{attempt}')
        finally:
            verify_frozen(root)
        result=measurement['exit_code'];elapsed=measurement['wall_seconds']
        if result:
            assert not output.exists(), 'failed CDR run published a success directory'
        assert result==0, 'physical CDR source execution failed; see native-tool diagnostic'
        manifest=json.loads((output/'manifest.json').read_text())
        assert Fraction(**manifest['until_seconds'])==Fraction(4096,10**9)
        assert manifest['analog_integral_strategy']=='constant-frequency-split-integral-modulo-v2'
        assert len(manifest['generated_integrals'])==1
        origins={o['id']:o for o in manifest['origins']}
        assert origins[manifest['generated_integrals'][0]['origin_id']]['instance_path']==['cdr_top','oscillator']
        grid=[json.loads(line) for line in (output/'cdr-vctrl.ndjson').read_text().splitlines()]
        assert len(grid)==4097
        for i,row in enumerate(grid):
            assert Fraction(**row['time'])==Fraction(i,10**9)
            assert math.isfinite(row['vctrl_volts'])
        events=[json.loads(line) for line in (output/'cdr-events.ndjson').read_text().splitlines()]
        assert {r['signal'] for r in events}=={'input_data','sliced_data','recovered_data','recovered_clock','up','dn'}
        assert all(r['value'] in (0,1) and r['origin_id'] in origins for r in events)
        rises=Counter(Fraction(**r['time']) for r in events if r['signal']=='recovered_clock' and r['value']==1)
        decisions=Counter(Fraction(**r['time']) for r in events if r['signal']=='recovered_data' and r['operation']!='initializer')
        assert rises==decisions
        assert manifest['ngspice_solver']['mode']=='explicit'
        requested=json.loads((root/'execution'/profile).read_bytes())['options']
        assert manifest['ngspice_solver']['requested_options']==manifest['ngspice_solver']['observed_options']==requested
        for name,digest in manifest['ngspice_solver']['artifacts'].items():
            assert hashlib.sha256((output/name).read_bytes()).hexdigest()==digest
        assert manifest['ngspice_shared_library_sha256']
        assert manifest['ngspice_storage_capability']['capability']=='circuit-scoped-save-none-v2'
        from amsforge.backends.ngspice.discontinuity import validate_discontinuity_evidence
        validate_discontinuity_evidence(manifest['ngspice_discontinuity_capability'],
                                       library_sha256=manifest['ngspice_shared_library_sha256'])
        from amsforge.backends.ngspice.crossing import validate_crossing_refinement, captured_crossing_endpoints
        from amsforge.bridges.config import parse_bridge_config
        validate_crossing_refinement(manifest['ngspice_crossing_refinement'],
            library_sha256=manifest['ngspice_shared_library_sha256'],
            endpoints=captured_crossing_endpoints(parse_bridge_config((root/'bridges.json').read_text(), 'bridges.json')))
        assert manifest['openvaf'] and manifest['ngspice'] and manifest['image_digest'] and manifest['project_revision']
        assert manifest['max_step_seconds']=={'numerator':1,'denominator':10**12}
        assert manifest['event_time_tolerance_seconds']=={'numerator':0,'denominator':1}
        assert set(manifest['cdr_observations'])=={'cdr-events.ndjson','cdr-vctrl.ndjson'}
        for name,digest in manifest['cdr_observations'].items():
            assert hashlib.sha256((output/name).read_bytes()).hexdigest()==digest
        summaries.append({'attempt':attempt,'max_rss_kib':measurement['max_rss_kib'],'wall_seconds':elapsed,'observations':manifest['cdr_observations'],
                          'clock_rises':sum(rises.values()),'vctrl_samples':len(grid)})
        (tmp_path/'physical-summary.json').write_text(json.dumps(summaries,indent=2)+'\n')
        outputs.append(output)
        verify_frozen(root)
        assert manifest['cdr_input_evidence']['schema_version']=='1.0'
        for name,digest in manifest['cdr_input_evidence']['artifacts'].items():
            assert hashlib.sha256((output/name).read_bytes()).hexdigest()==digest
        verification=tmp_path/f'cdr-verification-{attempt}'
        exit_code=main(['verify',str(output),'--reference',str(root),'--output-dir',str(verification)])
        summaries[-1]['verification_exit_code']=exit_code
        (tmp_path/'physical-summary.json').write_text(json.dumps(summaries,indent=2)+'\n')
        measured=json.loads((verification/'verification.json').read_text())
        summaries[-1].update(role=('nominal-1','nominal-2','refined')[attempt],
            manifest_sha256=hashlib.sha256((output/'manifest.json').read_bytes()).hexdigest(),
            result_sha256=hashlib.sha256((verification/'verification.json').read_bytes()).hexdigest(),
            profile_options=requested,profile_sha256=manifest['ngspice_solver']['artifacts']['inputs/solver-profile.json'],
            input_artifacts=manifest['cdr_input_evidence']['artifacts'],families=measured['families'])
        (tmp_path/'physical-summary.json').write_text(json.dumps(summaries,indent=2)+'\n')
        assert measured['provenance']['execution']['project_revision']==manifest['project_revision']
        assert measured['provenance']['execution']['ngspice_discontinuity_capability']==manifest['ngspice_discontinuity_capability']
        assert measured['provenance']['execution']['ngspice_crossing_refinement']==manifest['ngspice_crossing_refinement']
        assert measured['provenance']['run_artifacts']['manifest.json']==hashlib.sha256((output/'manifest.json').read_bytes()).hexdigest()
        repeat=tmp_path/f'cdr-verification-repeat-{attempt}'
        assert main(['verify',str(output),'--reference',str(root),'--output-dir',str(repeat)])==exit_code
        assert (verification/'verification.json').read_bytes()==(repeat/'verification.json').read_bytes()
        for format,suffix in (('markdown','md'),('text','txt')):
            report=tmp_path/f'cdr-report-{attempt}.{suffix}'
            repeated_report=tmp_path/f'cdr-report-repeat-{attempt}.{suffix}'
            assert main(['report',str(verification),'--format',format,'--output',str(report)])==0
            assert main(['report',str(repeat),'--format',format,'--output',str(repeated_report)])==0
            assert report.read_bytes()==repeated_report.read_bytes()
        assert exit_code==0 and measured['status']=='passed', 'physical CDR correlation failed; retain verification.json and inspect metric evidence'
        assert len(measured['families'])==6 and all(f['status']=='passed' for f in measured['families'].values())
        verifications.append(measured)
        verify_frozen(root)
    for name in ('cdr-events.ndjson','cdr-vctrl.ndjson'):
        assert (outputs[0]/name).read_bytes()==(outputs[1]/name).read_bytes()
    assert verifications[0]['dut_measurements']==verifications[1]['dut_measurements']
    assert verifications[0]['families']==verifications[1]['families']

    reference=load_reference(root)
    comparison=compare_precision(load_cdr_run(outputs[0],reference),load_cdr_run(outputs[2],reference),
                                 verifications[0]['dut_measurements'],verifications[2]['dut_measurements'])
    write_precision_summary(tmp_path/'precision-qualification.json',runs=tuple(summaries),comparisons=comparison)
    assert comparison['status']=='passed','CDR solver refinement is unstable; retain precision-qualification.json'
