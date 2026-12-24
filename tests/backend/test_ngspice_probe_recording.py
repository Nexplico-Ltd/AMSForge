# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from fractions import Fraction
import pytest
from tests.probes.conftest import make_context, mixed_context


def test_voltage_binding_requires_current_native_proof(mixed_context):
    from amsforge.probes import ProbeConfig, ProbeRequest, build_probe_environment, standard_operations, validate_probes
    from amsforge.probes.recording.model import RecordingPolicy
    from amsforge.probes.recording.prepare import prepare_recording
    from amsforge.probes.inventory import get_signal_inventory
    from amsforge.backends.ngspice.probe_recording import resolve_recording_voltages
    deck = b'N1 out af_instance\n'
    environment = build_probe_environment(mixed_context, deck_bytes=deck)
    signal = next(s for s in get_signal_inventory(mixed_context).signals if s.kind=='electrical_node')
    request = ProbeRequest('.'.join(signal.canonical_path),'voltage')
    plan = validate_probes(mixed_context,ProbeConfig((request,)),registry=standard_operations(),environment=environment).probe_plan
    prepared = prepare_recording(mixed_context,plan,RecordingPolicy(True),environment=environment,horizon=Fraction(1))
    bindings = resolve_recording_voltages(mixed_context, prepared, deck_bytes=deck)
    assert [(b.key,b.node,b.proof) for b in bindings] == [(signal.id,'out','capacitor_state')]
    with pytest.raises(ValueError):
        resolve_recording_voltages(mixed_context, prepared, deck_bytes=b'N1 changed af_instance\n')


def test_accepted_capture_excludes_regressed_callbacks_and_preserves_required_vectors(tmp_path,monkeypatch):
    from amsforge.backends.ngspice.cosim_adapter import NgspiceAnalogAdapter
    from amsforge.backends.ngspice.cosim_config import NgspiceCosimConfig, NgspiceA2DConfig
    from amsforge.backends.ngspice.probe_recording import VoltageRecordingBinding
    from tests.backend.test_ngspice_cosim_adapter import FakeLibrary
    from amsforge.runtime.cosim_contracts import A2DBinding
    import amsforge.backends.ngspice.cosim_adapter as module
    library = tmp_path/'libngspice.so'
    library.write_bytes(b'fake-native-boundary')
    monkeypatch.setattr(module,'verify_storage_capability',lambda path:{'library_sha256':'a'*64})
    deck = tmp_path/'test.cir'
    deck.write_text('V1 in 0 dc 0\nR1 in out 1k\nC1 out 0 1u\nC2 aux 0 1u\nR2 aux 0 1k\n.tran .01 1\n.end\n')
    fake = FakeLibrary(points=((0.,{'v(out)':0.,'v(aux)':0.2}),(.1,{'v(out)':.1,'v(aux)':.3})),
                       vector_names=('time','v(out)','v(aux)'))
    def factory(path,*,callbacks):
        fake.callbacks=callbacks
        return fake
    records=[]
    config=NgspiceCosimConfig((NgspiceA2DConfig('sense','out',1.),),(),Fraction(1,100),1.,library)
    adapter=NgspiceAnalogAdapter(deck,config,library_factory=factory,on_probe_observation=records.append,
        probe_bindings=(VoltageRecordingBinding('sig_'+'a'*64,'aux','capacitor_state'),))
    adapter.initialize((A2DBinding('sense','clk','sense'),),())
    adapter.advance(Fraction(1,10))
    adapter._on_data(.05,{'v(out)':0.,'v(aux)':99.})
    assert [(r.native_time_hex,r.value) for r in records] == [(float(0).hex(),.2),(.1.hex(),.3)]
    assert fake.callbacks.observation_names == frozenset(('v(out)','v(aux)'))
    assert adapter.sample_history == ()
    for index in range(1,10001):
        adapter._on_data(.1 + index * .00001, {'v(out)':.1,'v(aux)':.3})
        assert len(adapter._samples) < 1024
    adapter._consume_samples()
    assert adapter._samples == []
    assert adapter.sample_history == ()
    adapter.close()


def test_capture_rejects_interpolation_policy(tmp_path):
    from amsforge.backends.ngspice.probe_recording import validate_recording_deck
    with pytest.raises(ValueError):
        validate_recording_deck(b'circuit\n.options interp\n.tran .1 1\n.end\n')


def test_capture_rejects_missing_initial_native_sample(tmp_path,monkeypatch):
    from amsforge.backends.ngspice.cosim_adapter import NgspiceAnalogAdapter
    from amsforge.backends.ngspice.cosim_config import NgspiceCosimConfig
    from amsforge.backends.ngspice.probe_recording import VoltageRecordingBinding
    from tests.backend.test_ngspice_cosim_adapter import FakeLibrary
    from amsforge.runtime.cosim_contracts import CosimError
    import amsforge.backends.ngspice.cosim_adapter as module
    library=tmp_path/'libngspice.so'
    library.write_bytes(b'fake-native-boundary')
    monkeypatch.setattr(module,'verify_storage_capability',lambda path:{'library_sha256':'a'*64})
    class SilentLibrary(FakeLibrary):
        def load_deck(self,deck):
            self.callbacks.on_init_data(('time','v(aux)'))
    fake=SilentLibrary()
    def factory(path,*,callbacks):
        fake.callbacks=callbacks
        return fake
    deck=tmp_path/'test.cir'
    deck.write_text('C1 aux 0 1u\nR1 aux 0 1k\n.tran .01 1\n.end\n')
    adapter=NgspiceAnalogAdapter(deck,NgspiceCosimConfig((),(),Fraction(1,100),1.,library),
        library_factory=factory,on_probe_observation=lambda observation:None,
        probe_bindings=(VoltageRecordingBinding('sig_'+'a'*64,'aux','capacitor_state'),))
    with pytest.raises(CosimError,match='time-zero'):
        adapter.initialize((),())
