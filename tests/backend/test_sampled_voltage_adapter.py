# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from dataclasses import replace
from fractions import Fraction
import pytest
from amsforge.backends.ngspice.cosim_config import NgspiceSampledRealChannel
from amsforge.runtime.sampled_voltage import SampledRealBinding
from amsforge.runtime.cosim_contracts import CosimError,D2AUpdate
from tests.backend.test_ngspice_cosim_adapter import setup, verified_fake_capability


def sampled_setup(tmp_path,points=()):
    adapter,fake,a2d,d2a=setup(tmp_path,points=points)
    adapter.config=replace(adapter.config,sampled_real=(NgspiceSampledRealChannel('control','out'),))
    adapter.configure_samples((SampledRealBinding('sample','control_sample','control'),))
    return adapter,fake,a2d,d2a


def test_early_arrival_samples_earliest_voltage(tmp_path):
    adapter,fake,a2d,d2a=sampled_setup(tmp_path,((1.,{'v(out)':0.5}),(2.,{'v(out)':1.2})))
    adapter.initialize(a2d,d2a)
    assert adapter.sample_at(Fraction(0))[0].value==0.0
    assert adapter.advance(Fraction(1)).time==1
    arrival=adapter.advance(Fraction(3))
    assert arrival.time==2 and arrival.notifications
    # A later callback must not replace the immutable accepted arrival snapshot.
    adapter._on_data(3.,{'v(out)':9.})
    assert adapter.sample_at(Fraction(2))[0].value==1.2
    with pytest.raises(CosimError,match='arrival'):adapter.sample_at(Fraction(3))


def test_same_time_drive_does_not_replace_sample(tmp_path):
    adapter,_,a2d,d2a=sampled_setup(tmp_path,((.125,{'v(out)':1.2}),))
    adapter.initialize(a2d,d2a)
    arrival=adapter.advance(Fraction(1))
    before=adapter.sample_at(arrival.time)
    adapter.apply_updates(arrival.time,(D2AUpdate('drive','drive',1.8),))
    adapter.reevaluate(arrival.time)
    assert adapter.sample_at(arrival.time)==before


@pytest.mark.parametrize('node',('missing','in'))
def test_absent_or_direct_feedthrough_sample_node_rejected(tmp_path,node):
    adapter,_,a2d,d2a=sampled_setup(tmp_path)
    adapter.config=replace(adapter.config,sampled_real=(NgspiceSampledRealChannel('control',node),))
    with pytest.raises(CosimError):adapter.initialize(a2d,d2a)


def test_missing_or_nonfinite_vector_fails(tmp_path):
    adapter,fake,a2d,d2a=sampled_setup(tmp_path)
    fake.vector_names=('time',)
    with pytest.raises(CosimError,match='vector'):adapter.initialize(a2d,d2a)
    with pytest.raises(ValueError):NgspiceSampledRealChannel('', 'out')


def test_nonfinite_callback_fails_initialization(tmp_path):
    adapter,fake,a2d,d2a=sampled_setup(tmp_path)
    fake.points=[(0.,{'v(out)':float('nan')})]
    with pytest.raises(CosimError,match='non-finite'):adapter.initialize(a2d,d2a)


def test_project_mixed_derivative_lowering_keeps_observation(tmp_path):
    import json
    from amsforge.bridges.config import parse_bridge_config
    from amsforge.backends.ngspice.mixed_compile import render_mixed_backend
    from tests.bridges.test_sampled_real import sampled_configuration
    from tests.ir.test_project_ir import build
    data=sampled_configuration(); data['module']='top'
    data['bridges']['a2d']=[]; data['bridges']['d2a']=[]
    data['backends']['ngspice']['a2d']=[]; data['backends']['ngspice']['d2a']=[]
    config=parse_bridge_config(json.dumps(data),'sample.json')
    ir=build(tmp_path,'''module top(p); inout p; electrical p; real control_sample,x;
      analog begin I(p)<+1e-12*ddt(V(p)); end initial x=control_sample; endmodule''',config)
    resolved=replace(config,bridges=ir.bridges)
    first=render_mixed_backend(ir,resolved)
    assert 'ddt(' in first['model.va']
    assert json.loads(first['bridges.json'])['bridges']['sampled_real']
    assert first==render_mixed_backend(ir,resolved)


def test_sampled_zero_time_source_change_is_rejected(tmp_path):
    adapter,_,a2d,d2a=sampled_setup(tmp_path)
    adapter.initialize(a2d,d2a)
    with pytest.raises(CosimError,match='time-zero.*DC'):
        adapter.apply_updates(Fraction(0),(D2AUpdate('drive','drive',1.),))


@pytest.mark.parametrize('limit,above', ((Fraction(1,10**9),True),(Fraction(3,10**9),False)))
def test_binary64_time_stop_preserves_exact_endpoint(tmp_path,limit,above):
    assert (Fraction.from_float(float(limit)) > limit) is above
    adapter,_,a2d,d2a=sampled_setup(tmp_path,((float(limit),{'v(out)':0.0}),))
    adapter.initialize(a2d,d2a)
    arrival=adapter.advance(limit)
    assert arrival.time==limit
    assert adapter.sample_at(limit)[0].value==0.0


def test_streamed_observations_drain_callback_history(tmp_path):
    import json
    from amsforge.backends.ngspice.cosim_adapter import NgspiceAnalogAdapter
    from amsforge.runtime.trace_sink import TraceSink
    adapter,fake,a2d,d2a,sink=_streamed_adapter(tmp_path)
    fake.points=[(0.,{'v(out)':0.}),(.125,{'v(out)':1.2,'v(unused)':float('nan')})]
    adapter.initialize(a2d,d2a);adapter.advance(Fraction(1))
    assert adapter.sample_history==() and adapter._samples==[]
    rows=list(map(json.loads,sink.finish().read_text().splitlines()))
    assert len(rows)==2 and rows[-1]['voltages']=={'v(out)':1.2}


def test_model_state_port_after_first_two_nodes_is_recognized(tmp_path):
    adapter,fake,a2d,d2a=sampled_setup(tmp_path)
    adapter.config=replace(adapter.config,sampled_real=(NgspiceSampledRealChannel('control','third'),),
                           capacitor_state_nodes=('third',))
    model=tmp_path/'model.osdi';model.write_bytes(b'test-model')
    adapter.model_path=model
    adapter.deck.write_text('Model state\nN1 first second third af_instance\n.tran .01 1\n.end\n')
    adapter.config=replace(adapter.config,a2d=(),d2a=())
    fake.vector_names=('time','v(third)');fake.points=[(0.,{'v(third)':0.4})]
    adapter.initialize((),())
    assert adapter.sample_at(Fraction(0))[0].value==0.4


def test_streamed_observer_deck_uses_native_latest_value_storage(tmp_path):
    from amsforge.backends.ngspice.cosim_adapter import NgspiceAnalogAdapter
    from amsforge.runtime.trace_sink import TraceSink
    original,_,a2d,d2a=setup(tmp_path)
    sink=TraceSink(tmp_path)
    adapter=NgspiceAnalogAdapter(original.deck,original.config,observation_sink=sink,observation_nodes=('out',))
    text=adapter._validate_deck(a2d,d2a)
    assert '.save none\n' in text
    sink.abort()


def _streamed_adapter(tmp_path, *, valid=True, empty=False):
    import json
    from tests.backend.test_ngspice_storage import storage_metadata
    from amsforge.backends.ngspice.cosim_adapter import NgspiceAnalogAdapter
    from amsforge.backends.ngspice.cosim_config import NgspiceCosimConfig
    from amsforge.runtime.trace_sink import TraceSink
    original, fake, a2d, d2a = setup(tmp_path)
    library = tmp_path / 'library.so'; library.write_bytes(b'native fixture')
    if valid:
        from pathlib import Path
        Path(str(library)+'.storage.json').write_text(json.dumps(storage_metadata(library)))
    config = replace(original.config, library_path=library)
    if empty:
        config = NgspiceCosimConfig((), (), Fraction(1,100), 1., library)
        a2d = (); d2a = ()
        original.deck.write_text(original.deck.read_text().replace(' external', ''))
    sink = TraceSink(tmp_path)
    adapter = NgspiceAnalogAdapter(original.deck, config, library_factory=original._library_factory,
                                   observation_sink=sink, observation_nodes=() if empty else ('out',))
    return adapter, fake, a2d, d2a, sink


@pytest.mark.parametrize('empty', (False, True))
def test_streamed_save_none_and_verified_identity(tmp_path, empty):
    adapter, fake, a2d, d2a, sink = _streamed_adapter(tmp_path, empty=empty)
    adapter.deck.write_text(adapter.deck.read_text().replace('.end', '.save v(out)\n.save v(in)\n.end'))
    generated = adapter._validate_deck(a2d,d2a)
    assert generated.splitlines().count('.save none') == 1
    assert '.save v(out)' not in generated and '.save v(in)' not in generated
    adapter.initialize(a2d, d2a)
    evidence = adapter.storage_capability
    assert evidence['capability'] == 'circuit-scoped-save-none-v2'
    evidence['configure_args'].clear()
    assert adapter.storage_capability['configure_args']
    assert fake.callbacks.observation_names == (frozenset() if empty else frozenset({'v(out)'}))
    adapter.close(); sink.abort()


@pytest.mark.parametrize('corrupt', (False, True))
def test_invalid_storage_evidence_fails_before_native_start(tmp_path,corrupt):
    adapter, fake, a2d, d2a, sink = _streamed_adapter(tmp_path, valid=corrupt)
    if corrupt:
        adapter.config.library_path.write_bytes(b'changed binary')
    with pytest.raises(CosimError, match='bounded-storage'):
        adapter.initialize(a2d,d2a)
    assert fake.callbacks is None
    sink.abort()


def test_ordinary_api_preserves_save_cards_without_manifest(tmp_path):
    adapter, _, a2d, d2a = setup(tmp_path)
    adapter.deck.write_text(adapter.deck.read_text().replace('.end', '.save v(out)\n.end'))
    assert '.save v(out)' in adapter._validate_deck(a2d,d2a)
    adapter.initialize(a2d,d2a)
    assert adapter.storage_capability is None
    adapter.close()


def test_streamed_missing_configured_observation_fails(tmp_path):
    adapter, fake, a2d, d2a, sink = _streamed_adapter(tmp_path)
    fake.points = [(0., {'v(out)': 0.}), (.125, {'v(unused)': 1.})]
    adapter.initialize(a2d,d2a)
    with pytest.raises(CosimError, match='missing.*observed'):
        adapter.advance(Fraction(1))
    sink.abort()


def test_streamed_loader_uses_the_verified_resolved_binary(tmp_path, monkeypatch):
    from pathlib import Path
    adapter, fake, a2d, d2a, sink = _streamed_adapter(tmp_path)
    expected = adapter.config.library_path
    adapter.config = replace(adapter.config, library_path=Path('library.so'))
    original_factory = adapter._library_factory
    loaded = []
    def factory(path, *, callbacks):
        loaded.append(path)
        return original_factory(path, callbacks=callbacks)
    adapter._library_factory = factory
    monkeypatch.chdir(tmp_path)
    adapter.initialize(a2d,d2a)
    assert loaded == [expected]
    adapter.close(); sink.abort()


def test_grounded_model_port_is_not_an_observed_state_node(tmp_path):
    from amsforge.backends.ngspice.mixed_compile import bound_capacitor_state_nodes
    from tests.ir.test_project_ir import build
    module = build(tmp_path, '''module top(p,g); inout p,g; electrical p,g;
      analog begin I(p,g)<+1e-12*ddt(V(p,g)); end endmodule''')
    # ngspice has no voltage vector for its ground node, under either of its names.
    for ground in ('0', 'GND'):
        assert bound_capacitor_state_nodes(module, f'N1 state {ground} af_instance\n'.encode()) == ('state',)
