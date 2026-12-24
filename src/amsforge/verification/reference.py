# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Frozen reference integrity checks without reference-generator imports."""
import hashlib
from pathlib import Path

from .jsonio import canonical_json, capture, exact_time, finite, records, require, strict_json
from .model import ReferenceBundle

SOURCES=tuple(f'source/{name}.vams' for name in
              ('cdr_top','prbs','alexander_pd','charge_pump','loop_filter','vco'))
INPUTS=(*SOURCES,'scenario.json','policy.json','project.json','bridge_intent.json','measure.py',
        'reference/analog.py','reference/generate.py','reference/loop.py','reference/pd.py','reference/prbs.py')
DATA={'stimulus.json':'stimulus.json','stimulus.ndjson':'stimulus.ndjson',
      'golden/nominal.json':'reference/golden/nominal.json','convergence.json':'reference/convergence.json'}


def validate_measurement_shape(value: dict, label: str):
    require(type(value) is dict and type(value.get('locked')) is bool,f'{label}: invalid lock state')
    require(len(value.get('windows',[]))==32 and len(value.get('control',{}).get('trajectory_volts',[]))==4097,
            f'{label}: incomplete measurement dimensions')
    for window in value['windows']:
        require(type(window.get('locked')) is bool,f'{label}: invalid window lock')
        for name in ('start_seconds','end_seconds','frequency_error_ppm','phase_peak_seconds',
                     'phase_bias_seconds','up_pulses','dn_pulses','up_high_seconds','dn_high_seconds'):
            finite(window.get(name),f'{label}/windows/{name}')
    for number in value['control']['trajectory_volts']:
        finite(number,label+'/control')
    finite(value.get('steady_state_frequency_error_ppm'),label+'/frequency')
    for name in ('peak_seconds','bias_seconds'):
        finite(value.get('phase_error',{}).get(name),label+'/phase/'+name)
    for name in ('compared_bits','bit_errors'):
        number=value.get('recovered_data',{}).get(name)
        require(type(number) is int and number>=0,f'{label}: invalid recovered {name}')


def load_reference(root: Path) -> ReferenceBundle:
    artifacts={name:capture(root,name) for name in (*INPUTS,*DATA.values(),'reference/provenance.json','bridges.json','testbench.cir')}
    def read(name):
        value=strict_json(artifacts[name].content,name)
        require(type(value) is dict,f'{name}: expected object')
        return value
    provenance=read('reference/provenance.json');policy=read('policy.json')
    require(provenance.get('schema_version')=='1.0' and policy.get('schema_version')=='1.0','reference: unsupported schema')
    current={name:artifacts[name].sha256 for name in INPUTS}
    require(current==provenance.get('input_hashes'),'reference: frozen input hash mismatch')
    tree=hashlib.sha256(canonical_json({name:current[name] for name in SOURCES})).hexdigest()
    require(tree==provenance.get('source_tree_sha256')==policy.get('expected_source_sha256'),'reference: frozen source hash mismatch')
    require({name:artifacts[path].sha256 for name,path in DATA.items()}==provenance.get('data_hashes'),
            'reference: frozen data hash mismatch')
    golden=read('reference/golden/nominal.json');convergence=read('reference/convergence.json')
    require(golden.get('schema_version')=='1.0' and golden.get('stimulus_sha256')==artifacts['stimulus.json'].sha256,
            'reference: golden schema or stimulus hash mismatch')
    independent_generation = (provenance.get('generated_before_dut_cdr') is True or
        (provenance.get('generated_before_dut_cdr') is False and
         provenance.get('generation_context') == 'approved_reference_repair' and
         provenance.get('generated_before_qualification') is True))
    require(independent_generation and convergence.get('gate_passed') is True and
            golden.get('measurements',{}).get('locked') is True,'reference: independent lock/convergence evidence missing')
    require(policy['phase']['pairing']=='nearest_falling_edge' and
            exact_time(policy['timing']['ui_seconds'],'policy UI')==exact_time({'numerator':1,'denominator':10**9},'UI') and
            exact_time(policy['timing']['horizon_seconds'],'policy horizon')==exact_time({'numerator':4096,'denominator':10**9},'horizon'),
            'reference: unsupported CDR profile')
    require({name:policy['timing'][name] for name in ('window_bits','steady_state_windows','acquisition_persistence_windows',
                'pipeline_delay_bits','minimum_postlock_bits')}==dict(window_bits=128,steady_state_windows=4,
                acquisition_persistence_windows=4,pipeline_delay_bits=0,minimum_postlock_bits=512), 'reference: unsupported measurement timing')
    require(exact_time(policy['event_time_tolerance_seconds'],'policy event tolerance')==0,'reference: nonzero event tolerance')
    envelope=provenance['uncertainty_envelope']
    for budget,uncertainty in {'acquisition_seconds':'acquisition_seconds','steady_state_frequency_ppm':'frequency_ppm',
        'phase_peak_seconds':'phase_seconds','activity_seconds_per_window':'activity_seconds',
        'activity_pulses_per_window':'activity_pulses'}.items():
        limit=finite(policy['comparison'][budget],'policy/'+budget)
        require(10*finite(envelope[uncertainty],'uncertainty/'+uncertainty)<=limit<=policy['engineering_limits'][budget],
                f'policy/{budget}: uncertainty or engineering bound violated')
    control=policy['comparison']['control_volts']
    require(10*envelope['control_volts']<=control['absolute']<=policy['engineering_limits']['control_volts'],
            'policy: control uncertainty or engineering bound violated')
    require(finite(control['relative'],'control relative')>=0 and policy['comparison']['recovered_bit_errors']==0 and
            policy['comparison']['phase_peak_seconds']>=10*envelope['clock_edge_seconds'],'policy: invalid comparison budget')
    finite(policy['comparison']['phase_bias_seconds'],'phase bias budget')
    validate_measurement_shape(golden['measurements'],'golden')
    stimulus=records(artifacts['stimulus.ndjson'].content,'stimulus.ndjson')
    require(len(stimulus)==4096,'reference: incomplete stimulus')
    return ReferenceBundle(policy,stimulus,golden,provenance,tuple(artifacts[name] for name in sorted(artifacts)))
