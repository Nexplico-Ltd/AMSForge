# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Source monitor lifecycle and dedicated registration contract."""
from fractions import Fraction
from pathlib import Path
import ctypes
import pytest
from amsforge.frontend.source import SourceSpan, SourcePosition
from amsforge.runtime.cosim_contracts import CosimError
from amsforge.backends.ngspice.shared import NgspiceLibraryError
from tests.backend.test_ngspice_shared import FakeFunction, FakeLibrary, _load


def settings(count=1, direction=0):
    from amsforge.backends.ngspice.cosim_config import NgspiceCrossConfig
    return tuple(NgspiceCrossConfig(f'm{i}', 'clk', .9, direction, f'b{i}', SourceSpan('cross.va',SourcePosition(0,1,1),SourcePosition(9,1,10))) for i in range(count))


def monitors(count=1, direction=0):
    from amsforge.backends.ngspice.source_cross import SourceCrossMonitorSet
    return SourceCrossMonitorSet(settings(count,direction))


def test_zero_baseline_departure_touch_and_plateau():
    m=monitors();m.initialize({'clk':.9})
    assert not m.accept(Fraction(1),{'clk':1.},observation_id=1)
    assert not m.accept(Fraction(2),{'clk':.9},observation_id=2)
    assert not m.accept(Fraction(3),{'clk':1.},observation_id=3)
    assert not m.accept(Fraction(4),{'clk':.9},observation_id=4)
    assert not m.accept(Fraction(5),{'clk':.9},observation_id=5)
    n=m.accept(Fraction(6),{'clk':.8},observation_id=6)
    assert [(x.monitor_id,x.direction,x.observation_id) for x in n]==[('m0',-1,6)]


def test_filter_updates_history_and_duplicate_callback_is_idempotent():
    m=monitors(direction=1);m.initialize({'clk':1.})
    assert not m.accept(Fraction(1),{'clk':.8},observation_id=1)
    n=m.accept(Fraction(2),{'clk':1.},observation_id=2)
    assert len(n)==1
    assert not m.accept(Fraction(2),{'clk':1.},observation_id=2)
    with pytest.raises(CosimError):m.accept(Fraction(2),{'clk':.8},observation_id=2)


@pytest.mark.parametrize('value',[{}, {'clk':float('nan')}, {'clk':True}])
def test_baseline_and_batch_require_complete_finite_voltage(value):
    m=monitors()
    with pytest.raises(CosimError):m.initialize(value)
    m.initialize({'clk':.8})
    with pytest.raises(CosimError):m.accept(Fraction(1),value,observation_id=1)
    assert len(m.accept(Fraction(1),{'clk':1.},observation_id=1))==1


def test_same_endpoint_fans_out_with_one_native_slot():
    m=monitors(65)
    assert len(m.native_inventory)==1
    m.initialize({'clk':.8})
    assert len(m.accept(Fraction(1),{'clk':1.},observation_id=1))==65


def test_distinct_native_inventory_bound():
    from dataclasses import replace
    from amsforge.backends.ngspice.source_cross import SourceCrossMonitorSet
    base=settings(65)
    rows=tuple(replace(c,node=f'node{i}') for i,c in enumerate(base))
    assert len(SourceCrossMonitorSet(rows[:64]).native_inventory)==64
    with pytest.raises(CosimError,match='64'):SourceCrossMonitorSet(rows)


def test_source_registration_supports_zero_direction_and_separate_clear(monkeypatch):
    fake=FakeLibrary();calls=[]
    fake.ngSpice_ClearSourceCrossings=FakeFunction(lambda:calls.append('clear') or True)
    fake.ngSpice_AddSourceCrossing=FakeFunction(lambda *args:calls.append(args) or True)
    wrapper,_=_load(monkeypatch,fake)
    try:
        wrapper.configure_source_crossings((('clk',.9,0,1e-16),))
        assert calls==['clear',(b'clk',.9,0,1e-16)]
        assert fake.ngSpice_AddSourceCrossing.argtypes==[ctypes.c_char_p,ctypes.c_double,ctypes.c_int,ctypes.c_double]
        assert fake.ngSpice_AddSourceCrossing.restype is ctypes.c_bool
    finally:wrapper.close()


def test_source_registration_has_no_callback_fallback(monkeypatch):
    wrapper,_=_load(monkeypatch,FakeLibrary())
    try:
        with pytest.raises(NgspiceLibraryError,match='source crossing'):wrapper.configure_source_crossings((('clk',.9,0,1e-16),))
    finally:wrapper.close()


def test_endpoint_resolution_requires_actual_voltage_contribution(tmp_path):
    import json
    from tests.cross_helpers import SOURCE,cross_config
    from tests.ir.test_project_ir import build
    from amsforge.bridges.config import parse_bridge_config
    from amsforge.backends.ngspice.source_cross import resolve_source_cross
    cfg=parse_bridge_config(json.dumps(cross_config()),'bridges.json')
    module=build(tmp_path,SOURCE,cfg)
    rows=resolve_source_cross(module,cfg)
    assert rows[0].node=='clk' and rows[0].threshold==.9
    unsupported=build(tmp_path,SOURCE.replace('V(clk)<+1.8*phase;','I(clk)<+1.8*phase;'),cfg)
    with pytest.raises(CosimError,match='proven model_output'):resolve_source_cross(unsupported,cfg)


def test_missing_source_capability_refuses_arbitrary_library(tmp_path):
    from amsforge.backends.ngspice.source_cross import verify_source_cross_capability
    lib=tmp_path/'lib.so';lib.write_bytes(b'unqualified')
    with pytest.raises(NgspiceLibraryError,match='source crossing'):verify_source_cross_capability(lib)


@pytest.mark.parametrize('equations',[
    'V(clk)<+V(control);',
    'phase=2.0*V(control); V(clk)<+phase;',
    'phase=V(control)>0.0 ? 1.0 : 0.0; V(clk)<+phase;',
    'phase=idtmod(1e9,0.0,1.0); if(V(control)>0.0) V(clk)<+phase; else V(clk)<+0.0;',
])
def test_source_cross_refuses_algebraic_control_feedthrough(tmp_path,equations):
    import json
    from tests.cross_helpers import SOURCE,cross_config
    from tests.ir.test_project_ir import build
    from amsforge.bridges.config import parse_bridge_config
    from amsforge.backends.ngspice.source_cross import resolve_bound_source_cross
    source=SOURCE.replace('module top(clk)','module top(control,clk)').replace('output clk;','input control; electrical control; output clk;')
    source=source.replace('phase=idtmod(1e9,0.0,1.0);\n V(clk)<+1.8*phase;',equations)
    data=cross_config();data['bridges']['d2a']=[dict(id='drive',source='top.count',channel='drive',quantity='voltage',value_map=[[0,0.0],[1,0.01]],update='ideal')]
    data['backends']['ngspice']['d2a']=[dict(channel='drive',source_name='Vctl',source_kind='voltage')]
    cfg=parse_bridge_config(json.dumps(data),'bridges.json');module=build(tmp_path,source,cfg)
    deck=b'Feedthrough\n.model af_instance af_model\nVctl ctl 0 dc 0 external\nN1 ctl clk af_instance\n.tran 1p 4n\n.end\n'
    with pytest.raises(CosimError,match='feedthrough'):resolve_bound_source_cross(module,cfg,deck)


def test_source_adapter_preserves_forced_rational_time_and_accepted_identity(tmp_path,monkeypatch):
    from tests.backend.test_ngspice_cosim_adapter import FakeLibrary
    from amsforge.backends.ngspice import cosim_adapter as mod
    from amsforge.backends.ngspice.cosim_config import NgspiceCosimConfig
    from amsforge.runtime.cross_events import CrossBinding
    cs=settings(direction=1)
    lib=tmp_path/'lib.so';lib.write_bytes(b'fake binary')
    raw=b'{"qualified":true}'
    Path(str(lib)+'.source-cross.json').write_bytes(raw)
    cfg=NgspiceCosimConfig((),(),Fraction(1,100),1.,library_path=lib,model_output_nodes=('clk',),cross=cs)
    deck=tmp_path/'deck.cir';deck.write_text('Model\n.model af_instance af_model\nN1 clk af_instance\n.tran .01 1\n.end\n')
    model=tmp_path/'model.osdi';model.write_bytes(b'fake')
    limit=Fraction(1,10)
    fake=FakeLibrary(points=((0.,{'v(clk)':.8}),(float(limit),{'v(clk)':1.})),vector_names=('time','v(clk)'))
    calls=[];fake.configure_source_crossings=lambda records:calls.append(records)
    monkeypatch.setattr(mod,'verify_source_cross_capability',lambda path:{'qualified':True,'manifest_sha256':__import__('hashlib').sha256(raw).hexdigest()})
    monkeypatch.setattr(mod,'verify_crossing_capability',lambda path:{'qualified':True})
    def factory(path,*,callbacks):fake.callbacks=callbacks;return fake
    adapter=mod.NgspiceAnalogAdapter(deck,cfg,model_path=model,library_factory=factory)
    adapter.configure_cross_events(tuple(CrossBinding(c.monitor_id,c.body_id,c.direction,c.span) for c in cs))
    try:
        adapter.initialize((),())
        assert len(calls)==1
        a=adapter.advance(limit)
        assert a.time==limit and a.cross_notifications[0].observation_id==1
        assert len(calls)==1
        assert adapter._cross_observation_id==1
    finally:adapter.close()


@pytest.mark.parametrize('damage',['missing','patch','binary','probe','boolean','unknown','duplicate'])
def test_dedicated_capability_rejects_changed_identity(tmp_path,damage):
    import hashlib,json
    from amsforge.backends.ngspice.source_cross import verify_source_cross_capability, _SOURCE_IDENTITY
    lib=tmp_path/'lib.so';lib.write_bytes(b'qualified fixture')
    block={**_SOURCE_IDENTITY,'library_sha256':hashlib.sha256(lib.read_bytes()).hexdigest(),
           'physical_probes':dict(smooth='a'*64,zero_plateau='b'*64,capacity='c'*64,qualification_sha256=_SOURCE_IDENTITY_HASH())}
    if damage=='patch':block['source_cross_patch_sha256']='0'*64
    if damage=='binary':lib.write_bytes(b'changed')
    if damage=='probe':block['physical_probes'].pop('zero_plateau')
    if damage=='boolean':block['schema_version']=True
    if damage=='unknown':block['unknown']=True
    sidecar=Path(str(lib)+'.source-cross.json');sidecar.write_text(json.dumps(block))
    if damage=='missing':sidecar.unlink()
    if damage=='duplicate':sidecar.write_text(json.dumps(block)[:-1]+',"schema_version":1}')
    with pytest.raises(NgspiceLibraryError):verify_source_cross_capability(lib)


def _SOURCE_IDENTITY_HASH():
    import hashlib
    return hashlib.sha256((Path(__file__).parents[2]/'docker/ngspice/qualify-source-cross.py').read_bytes()).hexdigest()


def test_joint_inventory_refuses_65_before_loading_native_library(tmp_path):
    from dataclasses import replace
    from amsforge.backends.ngspice.cosim_config import NgspiceCosimConfig, NgspiceA2DConfig
    from amsforge.backends.ngspice.cosim_adapter import NgspiceAnalogAdapter
    from amsforge.runtime.cross_events import CrossBinding
    from amsforge.runtime.cosim_contracts import A2DBinding
    cs=tuple(replace(c,node=f'n{i}') for i,c in enumerate(settings(64)))
    cfg=NgspiceCosimConfig((NgspiceA2DConfig('a','other',.9,observation='model_output'),),(),Fraction(1,10),1.,cross=cs)
    def forbidden(*a,**k):raise AssertionError('must not load tools')
    a=NgspiceAnalogAdapter(tmp_path/'missing.cir',cfg,library_factory=forbidden)
    a.configure_cross_events(tuple(CrossBinding(c.monitor_id,c.body_id,c.direction,c.span) for c in cs))
    with pytest.raises(CosimError,match='64'):a.initialize((A2DBinding('a','a','a'),),())


def test_hierarchical_connected_port_alias_resolves_to_same_model_output(tmp_path):
    import json
    from tests.ir.test_project_ir import build
    from tests.cross_helpers import cross_config
    from amsforge.bridges.config import parse_bridge_config
    from amsforge.backends.ngspice.source_cross import resolve_source_cross
    text='''module child(clk); input clk; electrical clk; integer count;
      analog begin @(cross(V(clk)-.9,+1)) count=count+1; end endmodule
      module top(clk); output clk; electrical clk;
      analog begin V(clk)<+1; end child a(.clk(clk)); endmodule'''
    cfg=parse_bridge_config(json.dumps(cross_config('top.a.clk')),'cfg')
    module=build(tmp_path,text,cfg)
    assert resolve_source_cross(module,cfg)[0].node=='clk'


def test_source_runtime_deck_keeps_native_finalization_beyond_forced_horizon():
    from amsforge.backends.ngspice.runtime_deck import prepare_runtime_deck
    deck=b'Final boundary\nVclk clk 0 0\n.tran 1p 4n\n.end\n'
    legacy=prepare_runtime_deck(deck,max_step_seconds=Fraction(1,10**12),save_none=True,precision=None)
    guarded=prepare_runtime_deck(deck,max_step_seconds=Fraction(1,10**12),save_none=True,precision=None,source_cross=True)
    assert b'tran 9.9999999999999998e-13 4n 0' in legacy
    line=next(line for line in guarded.decode().splitlines() if line.startswith('tran '))
    assert float(line.split()[2])>4e-9


@pytest.mark.parametrize('stop',['nan','{tstop}','4frogs','0','1e999'])
def test_source_native_guard_refuses_unqualified_stop_expression(stop):
    from amsforge.backends.ngspice.runtime_deck import prepare_runtime_deck
    with pytest.raises(ValueError):prepare_runtime_deck(f'Title\nVclk clk 0 0\n.tran 1p {stop}\n.end\n'.encode(),max_step_seconds=Fraction(1,10**12),save_none=True,precision=None,source_cross=True)
