# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Self-contained verification schema, consistency validation, and provenance."""
from copy import deepcopy
from fractions import Fraction
import hashlib
import math
import re

from .compare import compare_cdr, FAMILIES
from .jsonio import canonical_json, finite, require, strict_json
from .model import CDRRun, ReferenceBundle, VerificationError
from .reference import SOURCES, validate_measurement_shape

PROFILE='cdr-nominal-4096ui-v1'
EXECUTION_FIELDS=('amsforge_version','openvaf','ngspice','project_revision','runtime_profile','base_image','image_digest',
                  'ir_schema_version','project_sha256','bridges_sha256','testbench_sha256','numerical_policy_sha256',
                  'until_tick','until_seconds','tick_period_seconds','event_time_tolerance_seconds','max_step_seconds',
                  'ngspice_shared_library_sha256','ngspice_storage_capability','analog_integral_strategy','generated_integrals',
                  'openmp_num_threads','ngspice_discontinuity_capability',
                  'wall_timeout_seconds','ngspice_thread_policy','execution_supervision','ngspice_crossing_refinement','source_cross_events')


def _overall(families):
    return 'passed' if all(families[name]['status']=='passed' for name in FAMILIES) else 'failed'


def build_verification(run: CDRRun, reference: ReferenceBundle, dut: dict, families: dict, identity: dict) -> dict:
    execution={name:deepcopy(run.manifest[name]) for name in EXECUTION_FIELDS if name in run.manifest}
    paths={row['path']:'source/'+row['path'].replace('\\','/').rsplit('/',1)[-1] for row in run.manifest['sources']}
    def normalize(value):
        if type(value) is dict:return {key:normalize(item) for key,item in value.items()}
        if type(value) is list:return [normalize(item) for item in value]
        return paths.get(value,value) if isinstance(value,str) else value
    execution=normalize(execution)
    execution['sources']=[dict(path=paths[row['path']],sha256=row['sha256']) for row in run.manifest['sources']]
    execution['origins']=normalize(run.manifest['origins'])
    value=dict(schema_version='1.1',profile=PROFILE,status=_overall(families),families=deepcopy(families),
               dut_measurements=deepcopy(dut),reference_measurements=deepcopy(reference.golden['measurements']),
               provenance=dict(execution=execution,verifier=deepcopy(identity),reference=deepcopy(reference.provenance),
                               reference_policy=deepcopy(reference.policy),
                               reference_policy_json=next(a.content.decode('utf-8') for a in reference.artifacts if a.name=='policy.json'),
                               run_artifacts={a.name:a.sha256 for a in run.artifacts},
                               reference_artifacts={a.name:a.sha256 for a in reference.artifacts}))
    execution['ngspice_solver'] = deepcopy(run.manifest.get('ngspice_solver', dict(schema_version='1.0',mode='unrecorded')))
    if 'ngspice_solver' in run.manifest:
        value['provenance']['solver_profile_json'] = next(a.content.decode('utf-8') for a in run.artifacts if a.name=='inputs/solver-profile.json')
    return validate_verification(value)


def _measurement(value,policy,label):
    validate_measurement_shape(value,label)
    require(value.get('units')==dict(time='seconds',voltage='volts',frequency_error='ppm'),f'{label}: invalid units')
    windows=value['windows'];ui=Fraction(**policy['timing']['ui_seconds']);width=policy['timing']['window_bits']*ui
    for i,window in enumerate(windows):
        require(window['start_seconds']==float(i*width) and window['end_seconds']==float((i+1)*width),f'{label}: inconsistent window boundaries')
        expected=(abs(window['frequency_error_ppm'])<=policy['lock']['frequency_ppm'] and
                  window['phase_peak_seconds']<=policy['lock']['phase_peak_ui']*float(ui) and
                  window['phase_peak_seconds']<=policy['phase']['max_pairing_ui']*float(ui))
        require(window['locked']==expected,f'{label}: inconsistent window lock')
        for signal in ('up','dn'):
            require(type(window[signal+'_pulses']) is int and window[signal+'_pulses']>=0 and
                    0<=window[signal+'_high_seconds']<=float(width),f'{label}: invalid activity interval')
    persistence=policy['timing']['acquisition_persistence_windows'];steady=policy['timing']['steady_state_windows']
    locked=all(w['locked'] for w in windows[-persistence:]);acquisition=None
    if locked:
        first=len(windows)
        for i in range(len(windows)-1,-1,-1):
            if not windows[i]['locked']:break
            first=i
        acquisition=windows[first]['start_seconds']
    require(value['locked']==locked and value.get('acquisition_seconds')==acquisition,f'{label}: inconsistent acquisition')
    frequency_terms=[w['frequency_error_ppm'] for w in windows[-steady:]]
    frequency_mean=sum(frequency_terms)/steady
    # Python 3.11 and 3.12 may serialize this same mean a few ULP apart.
    # Bound only the arithmetic consistency check; correlation limits are unchanged.
    frequency_rounding=len(frequency_terms)*math.ulp(frequency_mean)
    require(abs(value['steady_state_frequency_error_ppm']-frequency_mean)<=frequency_rounding,
            f'{label}: inconsistent steady frequency')
    require(value['phase_error']['peak_seconds']==max(w['phase_peak_seconds'] for w in windows[-steady:]),f'{label}: inconsistent phase peak')
    controls=value['control'];trajectory=controls['trajectory_volts']
    require(controls['final_volts']==trajectory[-1] and controls['minimum_volts']==min(trajectory) and controls['maximum_volts']==max(trajectory),
            f'{label}: inconsistent control summary')
    for signal in ('up','dn'):
        for field in ('pulses','high_seconds'):
            recorded=value['activity'][signal+'_'+field]
            parts=[w[signal+'_'+field] for w in windows]
            if field=='pulses':consistent=recorded==sum(parts)
            else:
                # Python 3.12 compensated sum and 3.11 sequential sum can differ.
                # This bound validates serialization arithmetic, not correlation.
                total=math.fsum(parts)
                consistent=abs(recorded-total)<=len(parts)*math.ulp(total)
            require(consistent,f'{label}: inconsistent activity summary')
    recovery=value['recovered_data'];count=recovery['compared_bits'];errors=recovery['bit_errors']
    require(errors<=count and recovery['correct_fraction']==((count-errors)/count if count else 0.0),f'{label}: inconsistent recovered correctness')
    require(locked or (count==0 and recovery.get('reason')),f'{label}: unlocked postlock recovery is unavailable')
    finite(value['phase_error']['bias_seconds'],label+'/phase bias')


def _validate_solver_provenance(provenance: dict) -> None:
    from amsforge.backends.ngspice.solver_profile import parse_solver_profile
    block=provenance['execution'].get('ngspice_solver')
    require(type(block) is dict,'verification.json: missing solver mode')
    if block.get('mode')=='unrecorded':
        require(block==dict(schema_version='1.0',mode='unrecorded') and 'solver_profile_json' not in provenance,
                'verification.json: fabricated unrecorded solver evidence')
        require('inputs/solver-profile.json' not in provenance['run_artifacts'],
                'verification.json: unrecorded solver with profile artifact')
        return
    fields={'schema_version','mode','requested_options','observed_options','artifacts','readback_method'}
    require(set(block)==fields and block['schema_version']=='1.0' and block['mode']=='explicit' and
            block['readback_method']=='current-options-after-time-zero-v1','verification.json: invalid solver block')
    require(type(provenance.get('solver_profile_json')) is str,'verification.json: missing embedded solver profile')
    raw=provenance['solver_profile_json'].encode('utf-8');precision=parse_solver_profile(raw)
    require((precision.reltol,precision.abstol,precision.vntol) in ((1e-6,1e-12,1e-9),(5e-7,5e-13,5e-10)),
            'verification.json: unsupported solver precision')
    for field in ('requested_options','observed_options'):
        options=block[field]
        require(type(options) is dict and set(options)==set(precision.options()) and
                all(type(v) in (int,float) for v in options.values()) and options==precision.options(),
                'verification.json: inconsistent solver options')
    inventory=block['artifacts'];expected={'inputs/solver-profile.json','ngspice-runtime.cir','ngspice-solver-options.txt'}
    require(type(inventory) is dict and set(inventory)==expected,'verification.json: invalid solver artifact inventory')
    for name in expected:
        require(inventory[name]==provenance['run_artifacts'].get(name) and re.fullmatch(r'[0-9a-f]{64}',str(inventory[name])),
                'verification.json: solver artifact binding mismatch')
    require(hashlib.sha256(raw).hexdigest()==inventory['inputs/solver-profile.json'],
            'verification.json: embedded solver profile hash mismatch')


def validate_verification(value: object) -> dict:
    try:
        value=strict_json(canonical_json(value),'verification.json')
        require(type(value) is dict and set(value)=={'schema_version','profile','status','families','dut_measurements','reference_measurements','provenance'},
                'verification.json: invalid fields')
        require(value['schema_version'] in ('1.0','1.1') and value['profile']==PROFILE,'verification.json: unsupported schema/profile')
        provenance=value['provenance'];execution=provenance['execution'];identity=provenance['verifier'];policy=provenance['reference_policy']
        require(type(provenance['reference_policy_json']) is str,'verification.json: invalid saved policy JSON')
        original_policy=provenance['reference_policy_json'].encode('utf-8')
        require(hashlib.sha256(original_policy).hexdigest()==provenance['reference_artifacts']['policy.json']==provenance['reference']['input_hashes']['policy.json'] and
                canonical_json(strict_json(original_policy,'saved policy'))==canonical_json(policy),
                'verification.json: embedded policy does not match reference hash')
        require(policy['schema_version']=='1.0' and policy['timing']['window_bits']==128 and
                policy['timing']['steady_state_windows']==4 and policy['timing']['acquisition_persistence_windows']==4 and
                Fraction(**policy['timing']['ui_seconds'])==Fraction(1,10**9) and
                Fraction(**policy['timing']['horizon_seconds'])==Fraction(4096,10**9),'verification.json: unsupported policy')
        for name in ('amsforge_version','openvaf','ngspice','runtime_profile','base_image'):
            require(type(execution.get(name)) is str and execution[name] and not execution[name].startswith(('unavailable','unresolved','not run')),
                    'verification.json: missing execution provenance '+name)
        require(re.fullmatch(r'sha256:[0-9a-f]{64}',str(execution.get('image_digest'))),'verification.json: invalid execution image digest')
        require(re.fullmatch(r'[0-9a-f]{64}',str(execution.get('ngspice_shared_library_sha256'))) and
                type(execution.get('ngspice_storage_capability')) is dict and
                execution.get('ngspice_storage_capability',{}).get('library_sha256')==execution['ngspice_shared_library_sha256'] and
                execution['ngspice_storage_capability'].get('capability')=='circuit-scoped-save-none-v2',
                'verification.json: missing native evidence')
        from .execution_evidence import validate_execution_evidence
        validate_execution_evidence(execution)
        if 'ngspice_crossing_refinement' in execution:
            from amsforge.backends.ngspice.crossing import validate_crossing_refinement
            from amsforge.backends.ngspice.shared import NgspiceLibraryError
            # Standalone CDR reports retain the fixed qualified clock inventory.
            try:
                validate_crossing_refinement(execution['ngspice_crossing_refinement'],
                    library_sha256=execution['ngspice_shared_library_sha256'], endpoints=[{
                        'bridge_id':'recovered_clock', 'node':'clock_voltage',
                        'threshold_volts':.9, 'hysteresis_volts':0., 'edge_direction':'both'}])
            except NgspiceLibraryError as exc:
                raise VerificationError(str(exc)) from exc
        if 'ngspice_discontinuity_capability' in execution:
            from amsforge.backends.ngspice.discontinuity import validate_discontinuity_evidence
            from amsforge.backends.ngspice.shared import NgspiceLibraryError
            try:
                validate_discontinuity_evidence(execution['ngspice_discontinuity_capability'],
                                               library_sha256=execution['ngspice_shared_library_sha256'])
            except NgspiceLibraryError as exc:
                raise VerificationError(str(exc)) from exc
        require(execution.get('analog_integral_strategy') in ('zero-origin-integral-modulo-v1','constant-frequency-split-integral-modulo-v2') and
                len(execution.get('generated_integrals',[]))==1 and execution.get('origins'),
                'verification.json: missing integral source evidence')
        if execution['analog_integral_strategy']=='constant-frequency-split-integral-modulo-v2':
            state=execution['generated_integrals'][0]
            require(type(state.get('constant_frequency_ir_expr_id')) is str and
                    bool(state['constant_frequency_ir_expr_id']),
                    'verification.json: missing conditioned integral identity')
        for revision in (execution.get('project_revision'),identity.get('revision')):
            require(re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}',str(revision)),'verification.json: invalid revision')
        require(identity.get('algorithm')=='cdr-correlation-v1' and identity.get('amsforge_version') and identity.get('python_version') and identity.get('modules'),
                'verification.json: missing verifier identity')
        for inventory in (provenance['run_artifacts'],provenance['reference_artifacts'],identity['modules']):
            require(type(inventory) is dict and inventory,'verification.json: missing artifact inventory')
            require(all(type(name) is str and not name.startswith('/') and '..' not in name.split('/') and
                        re.fullmatch(r'[0-9a-f]{64}',str(digest)) for name,digest in inventory.items()),'verification.json: invalid artifact identity')
        require({'manifest.json','model.ir.json','origin-map.json','cdr-events.ndjson','cdr-vctrl.ndjson'}<=set(provenance['run_artifacts']),
                'verification.json: incomplete run inventory')
        require({'inputs/project.json','inputs/bridges.json','inputs/testbench.cir',*('inputs/'+name for name in SOURCES)}<=set(provenance['run_artifacts']),
                'verification.json: incomplete captured input inventory')
        if value['schema_version']=='1.1':
            _validate_solver_provenance(provenance)
        source_rows=execution.get('sources',[])
        require(len(source_rows)==6 and {row['path'] for row in source_rows}==set(SOURCES),
                'verification.json: incomplete source identities')
        for row in source_rows:
            name=row['path']
            require(row['sha256']==provenance['run_artifacts']['inputs/'+name]==provenance['reference_artifacts'][name]==provenance['reference']['input_hashes'][name],
                    'verification.json: source identity mismatch')
        require({'policy.json','stimulus.ndjson','reference/provenance.json','reference/golden/nominal.json'}<=set(provenance['reference_artifacts']),
                'verification.json: incomplete reference inventory')
        _measurement(value['dut_measurements'],policy,'DUT');_measurement(value['reference_measurements'],policy,'reference')
        reference=ReferenceBundle(policy,(),{'measurements':value['reference_measurements']},provenance['reference'],())
        expected=compare_cdr(value['dut_measurements'],reference)
        require(value['families']==expected,'verification.json: inconsistent checks, limits or family statuses')
        require(value['status']==_overall(expected),'verification.json: inconsistent overall status')
        return value
    except (KeyError,TypeError,IndexError,AttributeError,ZeroDivisionError,OverflowError,RecursionError) as exc:
        raise VerificationError(f'verification.json: malformed result: {exc}') from exc
