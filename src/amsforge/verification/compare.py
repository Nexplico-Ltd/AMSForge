# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Named six-family numerical checks using the frozen comparison policy."""
from .jsonio import finite, require
from .model import ReferenceBundle

FAMILIES=('acquisition','frequency','phase','control','activity','recovered_data')


def _check(name,quantity,units,dut,reference,difference,limits,status,reason=None):
    return dict(id=name,quantity=quantity,units=units,dut=dut,reference=reference,
                difference=difference,limits=limits,status=status,reason=reason)


def _difference(name,units,dut,reference,limit):
    finite(dut,name);finite(reference,name);finite(limit,name+' limit')
    require(limit>=0,f'{name}: negative comparison budget')
    difference=abs(dut-reference)
    return _check(name,name,units,dut,reference,difference,{'absolute':limit},
                  'passed' if difference<=limit else 'failed',None if difference<=limit else 'absolute difference exceeds frozen budget')


def compare_cdr(dut: dict, reference: ReferenceBundle) -> dict:
    golden=reference.golden['measurements'];policy=reference.policy;budget=policy['comparison']
    checks={name:[] for name in FAMILIES}
    require(type(dut.get('locked')) is bool,'DUT measurement has invalid lock state')
    checks['acquisition'].append(_check('acquisition/locked','locked','boolean',dut['locked'],True,None,{'required':True},
                                     'passed' if dut['locked'] else 'failed',None if dut['locked'] else 'DUT did not acquire lock'))
    if dut['locked']:
        checks['acquisition'].append(_difference('acquisition/time','seconds',dut['acquisition_seconds'],
                                                 golden['acquisition_seconds'],budget['acquisition_seconds']))
    else:
        checks['acquisition'].append(_check('acquisition/time','acquisition','seconds',None,golden['acquisition_seconds'],None,
                                            {'absolute':budget['acquisition_seconds']},'unavailable','DUT did not acquire lock'))
    checks['frequency'].append(_difference('frequency/steady_state','ppm',dut['steady_state_frequency_error_ppm'],
                                            golden['steady_state_frequency_error_ppm'],budget['steady_state_frequency_ppm']))
    for name in ('peak','bias'):
        checks['phase'].append(_difference('phase/'+name,'seconds',dut['phase_error'][name+'_seconds'],
                                            golden['phase_error'][name+'_seconds'],budget['phase_'+name+'_seconds']))
    values=dut['control']['trajectory_volts'];expected=golden['control']['trajectory_volts']
    require(len(values)==len(expected)==4097,'control: incomplete comparison grid')
    for i,(actual,target) in enumerate(zip(values,expected)):
        finite(actual,'control');finite(target,'reference control')
        limit=budget['control_volts']['absolute']+budget['control_volts']['relative']*abs(target)
        engineering=policy['engineering_limits']['control_volts'];difference=abs(actual-target)
        passed=difference<=limit and difference<=engineering
        checks['control'].append(_check(f'control/{i}','Vctrl','volts',actual,target,difference,
                                        dict(comparison_volts=limit,engineering_volts=engineering),
                                        'passed' if passed else 'failed',None if passed else 'Vctrl exceeds comparison or engineering limit'))
    require(len(dut['windows'])==len(golden['windows'])==32,'activity: incomplete measurement windows')
    for i,(actual,target) in enumerate(zip(dut['windows'],golden['windows'])):
        require(actual['start_seconds']==target['start_seconds'] and actual['end_seconds']==target['end_seconds'],
                f'activity/{i}: window boundaries differ')
        for signal in ('up','dn'):
            for field,units,limit in (('pulses','pulses',budget['activity_pulses_per_window']),
                                      ('high_seconds','seconds',budget['activity_seconds_per_window'])):
                checks['activity'].append(_difference(f'activity/{i}/{signal}/{field}',units,actual[signal+'_'+field],target[signal+'_'+field],limit))
    recovery=dut['recovered_data'];original=golden['recovered_data']
    for field in ('compared_bits','bit_errors'):
        require(type(recovery.get(field)) is int and recovery[field]>=0,f'recovered_data: invalid {field}')
    require(recovery['bit_errors']<=recovery['compared_bits'],'recovered_data: errors exceed compared bits')
    if not dut['locked']:
        checks['recovered_data'].append(_check('recovered_data/postlock','postlock correctness','bits',None,
                                              original['bit_errors'],None,{'maximum_errors':budget['recovered_bit_errors']},
                                              'unavailable','DUT did not acquire lock; postlock correctness is unavailable'))
    else:
        minimum=policy['timing']['minimum_postlock_bits'];count=recovery['compared_bits'];errors=recovery['bit_errors']
        checks['recovered_data'].append(_check('recovered_data/count','compared bits','bits',count,original['compared_bits'],
                                               abs(count-original['compared_bits']),{'minimum_bits':minimum},
                                               'passed' if count>=minimum else 'failed',None if count>=minimum else 'insufficient postlock bits'))
        checks['recovered_data'].append(_check('recovered_data/errors','bit errors','bits',errors,original['bit_errors'],
                                               abs(errors-original['bit_errors']),{'maximum_errors':budget['recovered_bit_errors']},
                                               'passed' if errors<=budget['recovered_bit_errors'] else 'failed',
                                               None if errors<=budget['recovered_bit_errors'] else 'postlock bit errors exceed frozen budget'))
    return {name:dict(status='failed' if any(c['status']=='failed' for c in rows) else
                     'unavailable' if any(c['status']=='unavailable' for c in rows) else 'passed',checks=rows)
            for name,rows in checks.items()}
