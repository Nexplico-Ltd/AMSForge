# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Private isolated native exercises for M8.1, never source mapping qualification."""
import argparse
import os
from pathlib import Path
import re
import subprocess
from .compile import render_backend_source_text
from .inspection_evidence import canonical, load_inspection_policy
from .inspection_identity import file_digest, installation_root
from .native_capability import probe_decks, _event_history
from .shared import NgspiceSharedLibrary, SharedCallbacks, NgspiceLibraryError


def probe_decks_for(probe_id):
    decks=probe_decks()
    if probe_id in ('adc','adc-repeat'):
        return {name:decks['adc_'+name] for name in ('below','equal','above')}
    if probe_id=='dac': return {'negative':decks['dac_negative']}
    if probe_id=='dff': return {'clocked':decks['dff_available']}
    if probe_id=='lifecycle':
        return {name:f'AMSForge {name} lifecycle\nV{name} out 0 {value}\nR{name} out 0 1meg\n.tran 10p 4n\n.end\n'
                for name,value in [('first','0.25'),('second','0.75')]}
    if probe_id=='osdi-composition':
        return {'composition': 'AMSForge OSDI XSPICE composition\nVinput input 0 0.6\n.model af_instance af_model\nN1 input out af_instance\nAadc [out] [bit] adc\n.model adc adc_bridge(in_low=0.9 in_high=0.9 rise_delay=0 fall_delay=0)\n.tran 10p 4n\n.end\n'}
    return {}


def execute_probe(probe_id: str, library: Path, work: Path) -> dict:
    policy=load_inspection_policy()
    if probe_id not in policy['probes']: raise ValueError('unknown inspection probe')
    library=Path(library).resolve(strict=True); work=Path(work).resolve(strict=True)
    value=dict(probe_id=probe_id,status='pass',code='observed-behavior',samples=[],events=[],apis=[],inputs=[])
    def input_file(path):
        value['inputs'].append(dict(path='model.osdi' if path==Path('model.osdi') else str(path.resolve()),sha256=file_digest(path)))
    input_file(library)
    os.environ.update(SPICE_SCRIPTS=str(work),SPICE_USERINIT_DIR=str(work),OMP_NUM_THREADS='1')
    os.chdir(work)
    Path('spinit').write_text('* Controlled M8.1 initialization\nset num_threads=1\n')
    Path('.spiceinit').write_text('* Controlled M8.1 user initialization\n')
    for name in ('analog.cm','digital.cm'):
        target=library.parent/'ngspice'/name
        input_file(target)
        Path(name).symlink_to(target)
    if probe_id=='osdi-composition':
        compiler=installation_root(library)/'tools/openvaf/bin/openvaf'
        if not compiler.is_file():
            value.update(status='unavailable',code='missing-composition-compiler'); return value
        fixture=Path(__file__).with_name('inspection_fixtures')/'gain.vams'
        input_file(compiler); input_file(fixture)
        Path('model.va').write_text(render_backend_source_text(fixture.read_text(),Path('gain.vams'))[0])
        # All compiler output is inherited by bounded parent pipes.
        if subprocess.run([str(compiler),'--version'],check=False).returncode or subprocess.run([str(compiler),'model.va'],check=False).returncode or not Path('model.osdi').is_file():
            value.update(status='fail',code='composition-compile-failed'); return value
        input_file(Path('model.osdi'))
    label=['initialization']
    logs=Path('native.log').open('w')
    count=[0]
    def on_message(message):
        count[0]+=len(message.encode())+1
        if count[0]>policy['limits']['log_bytes']: raise ValueError('native log limit')
        logs.write(message.replace(str(work),'<probe>')+'\n'); logs.flush()
        if re.search(r'\berror\b|fatal|aborted|unknown parameter|unrecognized',message,re.I):
            raise ValueError('native diagnostic failure')
    def on_data(time,values):
        if len(value['samples'])>=policy['limits']['observations']: raise ValueError('observation limit')
        value['samples'].append(dict(circuit=label[0],time=time,values=dict(values)))
    try:
        with NgspiceSharedLibrary.load(library,callbacks=SharedCallbacks(on_message=on_message,on_data=on_data)) as native:
            if probe_id=='api':
                value['apis']=[dict(name=api['name'],present=getattr(native._library,api['name'],None) is not None) for api in policy['apis']]
                if any(api['required'] and not row['present'] for api,row in zip(policy['apis'],value['apis'])):
                    value.update(status='fail',code='missing-required-api')
                else: value['code']='symbol-presence'
            for model in ('analog.cm','digital.cm'): native.command('codemodel ./'+model)
            native.command('set num_threads=1')
            if probe_id=='osdi-composition': native.command('osdi model.osdi')
            for name,deck_text in probe_decks_for(probe_id).items():
                label[0]=name
                deck=Path(name+'.cir'); deck.write_text(deck_text)
                native.load_deck(deck)
                native.command('stop when time=3n')
                native.command('run'); native.wait_until_stopped(1.0)
                history=()
                if probe_id!='lifecycle':
                    history=_event_history(native._library) or ()
                    value['events'].extend(dict(circuit=name,time=row['time'],value=row['value']) for row in history)
                    states=[row['value'][0] for row in history]
                    expected={'below':'0','above':'1','negative':'1','clocked':'1','composition':'1'}.get(name)
                    if not states or expected is not None and expected not in states:
                        value.update(status='fail',code='model-observation-mismatch')
                samples=[row for row in value['samples'] if row['circuit']==name]
                if not samples: value.update(status='fail',code='missing-analog-observation')
                target={'first':.25,'second':.75,'negative':-1.8,'composition':1.2}.get(name)
                if target is not None and (not samples or any('out' not in row['values'] or abs(row['values']['out']-target)>1e-12 for row in samples)):
                    value.update(status='fail',code='analog-observation-mismatch')
                native.command('delete all'); native.command('destroy all'); native.command('remcirc')
    finally:
        logs.close()
    from .inspection_process import validate_result
    try: validate_result(canonical(value),probe_id)
    except ValueError: value.update(status='fail',code='incomplete-probe-observations')
    return value


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--probe',required=True); parser.add_argument('--library',type=Path,required=True); parser.add_argument('--work',type=Path,required=True)
    args=parser.parse_args()
    try:
        value=execute_probe(args.probe,args.library,args.work)
    except (OSError,ValueError,TimeoutError,NgspiceLibraryError):
        value=dict(probe_id=args.probe,status='fail',code='native-exercise-failed',samples=[],events=[],apis=[],inputs=[])
    (args.work/'result.json').write_bytes(canonical(value))
    return 0


if __name__=='__main__': raise SystemExit(main())
