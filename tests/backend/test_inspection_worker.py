# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
from pathlib import Path
from types import SimpleNamespace
import pytest
from amsforge.backends.ngspice import inspection_worker as module
from amsforge.backends.ngspice.inspection_evidence import load_inspection_policy


@pytest.fixture
def fake(tmp_path,monkeypatch):
    library=tmp_path/'space install/tools/ngspice-storage/lib/libngspice.so'
    library.parent.mkdir(parents=True); library.write_bytes(b'fake')
    models=library.parent/'ngspice'; models.mkdir()
    for name in ('analog.cm','digital.cm'): (models/name).write_bytes(b'model')
    work=tmp_path/'work'; work.mkdir()
    monkeypatch.chdir(tmp_path)
    calls=[]
    class Native:
        _library=SimpleNamespace(**{api['name']:lambda:None for api in load_inspection_policy()['apis'] if api['required']})
        def __enter__(self): return self
        def __exit__(self,*args): calls.append('close')
        def command(self,text):
            calls.append(text)
            if text == 'run':
                self.callbacks.on_data(0.0,{'out':self.voltage})
                self.callbacks.on_data(3e-9,{'out':self.voltage})
        def load_deck(self,path):
            calls.append('load:'+path.name)
            self.voltage=0.75 if 'second' in path.name else 0.25
        def wait_until_stopped(self,seconds): calls.append('stopped')
    native=Native()
    def load(path,callbacks): native.callbacks=callbacks; return native
    monkeypatch.setattr(module.NgspiceSharedLibrary,'load',load)
    monkeypatch.setattr(module,'_event_history',lambda h: ({'time':0.,'value':'0s'}, {'time':1e-9,'value':'1s'}))
    return library,work,calls,native


def test_explicit_models_and_controlled_initialization(fake):
    library,work,calls,_=fake
    result=module.execute_probe('api',library,work)
    assert result['status']=='pass'
    assert 'codemodel ./analog.cm' in calls and 'codemodel ./digital.cm' in calls
    assert (work/'spinit').is_file() and (work/'.spiceinit').is_file()


def test_model_success_requires_observation(fake,monkeypatch):
    library,work,_,_=fake
    monkeypatch.setattr(module,'_event_history',lambda _: ())
    assert module.execute_probe('adc',library,work)['status']=='fail'


def test_expected_adc_semantic_mismatch_does_not_qualify_mapping(fake):
    library,work,_,_=fake
    result=module.execute_probe('adc',library,work)
    assert 'qualified_mappings' not in result
    assert module.probe_decks_for('adc')['equal'].find('dc 0.9\n')>=0


def test_same_child_second_circuit_has_distinct_state(fake):
    library,work,calls,_=fake
    result=module.execute_probe('lifecycle',library,work)
    assert result['status']=='pass'
    assert calls.index('stopped') < calls.index('remcirc') < calls.index('load:second.cir')
    assert {row['circuit'] for row in result['samples']}=={'first','second'}


def test_missing_composition_prerequisite_is_unavailable(fake):
    library,work,_,_=fake
    assert module.execute_probe('osdi-composition',library,work)['status']=='unavailable'


def test_paths_with_spaces_use_safe_native_aliases(fake):
    library,work,calls,_=fake
    module.execute_probe('api',library,work)
    assert all('space install' not in c for c in calls)


def test_probe_cleanup_waits_for_stop(fake):
    library,work,calls,_=fake
    module.execute_probe('lifecycle',library,work)
    assert calls[-1]=='close'
    assert calls.count('stopped')==2


def test_time_zero_only_cannot_satisfy_lifecycle(fake):
    library,work,calls,native=fake
    original=native.command
    def command(text):
        if text=='run': native.callbacks.on_data(0.,{'out':native.voltage})
        else: original(text)
    native.command=command
    assert module.execute_probe('lifecycle',library,work)['status']=='fail'
