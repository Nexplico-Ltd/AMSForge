# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.

from fractions import Fraction
from pathlib import Path
import time

import pytest

from amsforge.backends.ngspice.cosim_adapter import NgspiceAnalogAdapter
from amsforge.backends.ngspice.cosim_config import (
    NgspiceA2DConfig, NgspiceCosimConfig, NgspiceD2AChannel,
)
from amsforge.backends.ngspice.shared import StopReason
from amsforge.backends.ngspice import cosim_adapter as adapter_module


@pytest.fixture(autouse=True)
def verified_fake_capability(monkeypatch):
    from tests.backend.crossing_evidence import capability
    monkeypatch.setattr(adapter_module, 'verify_crossing_capability', lambda path: capability(), raising=False)
    # Only the native-file boundary is replaced; adapter semantics stay real.
    monkeypatch.setattr(adapter_module, 'verify_discontinuity_capability',
                        lambda path: {'capability': 'external-discontinuity-v1'}, raising=False)
from amsforge.runtime.cosim_contracts import (
    A2DBinding, CosimError, D2ABinding, D2AUpdate,
)


class FakeLibrary:
    def __init__(self, *, points=(), vector_names=("time", "v(out)")):
        self.callbacks = None
        self.points = list(points)
        self.vector_names = vector_names
        self.commands = []
        self.breakpoints=[]
        self.sources = ()
        self.running = False
        self.sync_arguments = None
        self.sync_steps = []
        self.notifications = 0
        self.notification_failure = False
        self.closed = False
        self.crossings=[]

    def configure_crossings(self, records):
        self.crossings.append(records)

    def notify_external_discontinuity(self):
        if self.notification_failure:
            raise RuntimeError('native discontinuity rejected')
        self.notifications += 1
        self.commands.append('notify-discontinuity')

    def load_deck(self, deck):
        self.deck = Path(deck)
        self.callbacks.on_init_data(self.vector_names)
        time_value, vectors = self.points.pop(0)
        self.callbacks.on_data(time_value, vectors)

    def set_breakpoint(self,time):
        self.breakpoints.append(time)

    def register_external_sources(self, sources):
        self.sources = sources

    def command(self, command):
        self.commands.append(command)
        if command == "resume":
            if self.sync_arguments is not None:
                self.sync_steps.append(self.callbacks.on_sync(*self.sync_arguments))
            point = self.points.pop(0) if self.points else None
            if point is not None:
                time_value, vectors = point
                self.callbacks.on_data(time_value, vectors)

    def clear_command_history(self):
        pass

    def wait_until_stopped(self, timeout):
        return StopReason(None, ())

    def close(self):
        self.running = False
        self.closed = True


def setup(tmp_path, *, points=(), config=None):
    deck = tmp_path / "test.cir"
    deck.write_text("Vdrive in 0 dc 0 external\nR1 in out 1k\nC1 out 0 1u\n.tran 0.01 1\n.end\n", encoding="utf-8")
    config = config or NgspiceCosimConfig(
        (NgspiceA2DConfig("sense", "out", 1.0, 0.2),),
        (NgspiceD2AChannel("drive", "Vdrive", "voltage"),),
        Fraction(1, 100), 1.0,
    )
    points = tuple(points)
    if not points or points[0][0] != 0.0:
        points = ((0.0, {"v(out)": 0.0}), *points)
    fake = FakeLibrary(points=points)

    def factory(path, *, callbacks):
        fake.callbacks = callbacks
        return fake

    adapter = NgspiceAnalogAdapter(deck, config, library_factory=factory)
    a2d = (A2DBinding("sense", "clk", "sense"),)
    d2a = (D2ABinding("drive", "out", "drive", ((0, 0.0), (1, 1.8))),)
    return adapter, fake, a2d, d2a


def test_initializes_all_a2d_baselines_at_zero(tmp_path):
    config = NgspiceCosimConfig(
        (NgspiceA2DConfig("a", "out", 1.0), NgspiceA2DConfig("b", "out", 2.0)),
        (), Fraction(1, 100), 1.0,
    )
    adapter, _, _, _ = setup(tmp_path, points=((0.0, {"v(out)": 1.5}),), config=config)
    arrival = adapter.initialize(
        (A2DBinding("a", "a", "a"), A2DBinding("b", "b", "b")), (),
    )
    assert arrival.time == 0
    assert [(item.bridge_id, item.value) for item in arrival.notifications] == [("a", 1), ("b", 0)]


def test_final_changed_sources_notify_once_before_resume(tmp_path):
    adapter, fake, a2d, d2a = setup(tmp_path, points=((.1, {'v(out)': 0.}), (.2, {'v(out)': 0.})))
    adapter.initialize(a2d, d2a)
    adapter.advance(Fraction(1, 10))
    adapter.apply_updates(Fraction(1, 10), (D2AUpdate('drive', 'drive', 1.),))
    adapter.reevaluate(Fraction(1, 10))
    adapter.apply_updates(Fraction(1, 10), (D2AUpdate('drive', 'drive', 1.8),))
    assert fake.notifications == 0
    adapter.advance(Fraction(1, 5))
    assert fake.notifications == 1
    assert fake.commands.index('notify-discontinuity') < len(fake.commands)-1
    assert fake.commands[-1] == 'resume'
    assert fake.sources[0].value_at(.2) == 1.8


@pytest.mark.parametrize('changes', [(), (0.,), (1.8, 0.)])
def test_restored_empty_unchanged_and_zero_time_updates_do_not_notify(tmp_path, changes):
    adapter, fake, a2d, d2a = setup(tmp_path, points=((.1, {'v(out)': 0.}), (.2, {'v(out)': 0.})))
    adapter.initialize(a2d, d2a)
    adapter.apply_updates(Fraction(0), (D2AUpdate('drive', 'drive', 1.),))
    adapter.advance(Fraction(1, 10))
    assert fake.notifications == 0
    adapter.apply_updates(Fraction(1, 10), (D2AUpdate('drive', 'drive', 0.),))
    for value in changes:
        adapter.apply_updates(Fraction(1, 10), (D2AUpdate('drive', 'drive', value),))
    adapter.apply_updates(Fraction(1, 10), (D2AUpdate('drive', 'drive', 1.),))
    adapter.advance(Fraction(1, 5))
    assert fake.notifications == 0


def test_update_batch_is_atomic(tmp_path):
    config = NgspiceCosimConfig((NgspiceA2DConfig('sense', 'out', 1., .2),),
        (NgspiceD2AChannel('drive', 'Vdrive', 'voltage'),
         NgspiceD2AChannel('second', 'Vsecond', 'voltage')), Fraction(1, 100), 1.)
    adapter, fake, a2d, d2a = setup(tmp_path, config=config)
    adapter.deck.write_text(adapter.deck.read_text().replace('.end', 'Vsecond aux 0 dc 0 external\n.end'))
    d2a += (D2ABinding('second', 'aux', 'second', ((0, 0.), (1, 1.8))),)
    adapter.initialize(a2d, d2a)
    with pytest.raises(CosimError):
        adapter.apply_updates(Fraction(0), (D2AUpdate('drive', 'drive', 1.),
                                           D2AUpdate('second', 'second', float('nan'))))
    assert fake.sources[0].value_at(0.) == 0.
    with pytest.raises(CosimError):
        adapter.apply_updates(Fraction(0), (D2AUpdate('drive', 'wrong', 1.),))
    assert fake.sources[0].value_at(0.) == 0.


@pytest.mark.parametrize('missing', [False, True])
def test_notification_failure_is_terminal(tmp_path, missing):
    adapter, fake, a2d, d2a = setup(tmp_path, points=((.1, {'v(out)': 0.}), (.2, {'v(out)': 0.})))
    adapter.initialize(a2d, d2a)
    adapter.advance(Fraction(1, 10))
    adapter.apply_updates(Fraction(1, 10), (D2AUpdate('drive', 'drive', 1.),))
    fake.notification_failure = True
    if missing:
        fake.notify_external_discontinuity = None
    count = fake.commands.count('resume')
    with pytest.raises(CosimError, match='discontinuity') as error:
        adapter.advance(Fraction(1, 5))
    assert fake.closed
    assert error.value.time == Fraction(1, 10)
    assert error.value.bridge_ids == ('drive',)
    assert fake.commands.count('resume') == count
    with pytest.raises(CosimError, match='terminal'):
        adapter.advance(Fraction(1, 5))


def test_discontinuity_capability_is_a_copy(tmp_path):
    adapter, _, a2d, d2a = setup(tmp_path)
    adapter.initialize(a2d, d2a)
    recorded = adapter.discontinuity_capability
    recorded['capability'] = 'changed'
    assert adapter.discontinuity_capability['capability'] == 'external-discontinuity-v1'


def test_d2a_requires_capability_before_load(tmp_path, monkeypatch):
    adapter, fake, a2d, d2a = setup(tmp_path)
    def reject(path):
        raise RuntimeError('unqualified discontinuity binary')
    monkeypatch.setattr(adapter_module, 'verify_discontinuity_capability', reject)
    with pytest.raises(CosimError, match='discontinuity'):
        adapter.initialize(a2d, d2a)
    assert not hasattr(fake, 'deck')


def test_no_d2a_needs_no_capability(tmp_path, monkeypatch):
    config = NgspiceCosimConfig((), (), Fraction(1, 100), 1.)
    adapter, fake, _, _ = setup(tmp_path, config=config)
    def reject(path):
        raise AssertionError('capability must not be read')
    monkeypatch.setattr(adapter_module, 'verify_discontinuity_capability', reject)
    adapter.initialize((), ())
    assert adapter.discontinuity_capability is None


def test_advance_stops_at_earliest_event_or_crossing(tmp_path):
    adapter, _, a2d, d2a = setup(tmp_path, points=((0.125, {"v(out)": 1.2}),))
    adapter.initialize(a2d, d2a)
    arrival = adapter.advance(Fraction(1, 4))
    assert arrival.time == Fraction.from_float(0.125)
    assert [(item.bridge_id, item.value) for item in arrival.notifications] == [("sense", 1)]


def test_advance_never_passes_limit(tmp_path):
    adapter, _, a2d, d2a = setup(tmp_path, points=((0.5, {"v(out)": 0.0}),))
    adapter.initialize(a2d, d2a)
    with pytest.raises(CosimError, match="past requested limit"):
        adapter.advance(Fraction(1, 4))


def test_sync_step_is_limited_to_exact_requested_endpoint(tmp_path):
    adapter, fake, a2d, d2a = setup(tmp_path)
    adapter.initialize(a2d, d2a)
    limit = Fraction(1377747913, 500000000000000)
    actual = 2.7554958257e-6
    fake.sync_arguments = (actual, 8e-15, 7e-15, 0, 0, 0)
    adapter.advance(limit)

    assert fake.sync_steps == [float(limit) - actual]
    assert adapter._sync_limit is None


def test_sync_step_is_not_changed_during_convergence_callback(tmp_path):
    adapter, _, a2d, d2a = setup(tmp_path)
    adapter.initialize(a2d, d2a)
    adapter._sync_limit = Fraction(1, 1000)

    assert adapter._limit_sync_step(0.0009, 0.0002, 0.0002, 0, 0, 1) is None


def test_earlier_callback_does_not_regress_observation_time(tmp_path):
    adapter, _, a2d, d2a = setup(tmp_path)
    adapter.initialize(a2d, d2a)
    adapter._on_data(0.2, {"v(out)": 0.2})

    adapter._on_data(0.1, {"v(out)": 0.1})

    assert adapter._last_time == Fraction.from_float(0.2)
    assert adapter._last_values["v(out)"] == 0.2


def test_crossing_rearms_after_hysteresis(tmp_path):
    adapter, _, a2d, d2a = setup(tmp_path, points=(
        (0.1, {"v(out)": 1.2}), (0.2, {"v(out)": 0.8}),
        (0.3, {"v(out)": 0.7}), (0.4, {"v(out)": 1.2}),
    ))
    adapter.initialize(a2d, d2a)
    assert adapter.advance(Fraction(1)).notifications[0].value == 1
    assert adapter.advance(Fraction(1)).notifications[0].value == 0
    assert adapter.advance(Fraction(1)).notifications == ()
    assert adapter.advance(Fraction(1)).notifications[0].value == 1


def test_apply_updates_batches_channels_in_binding_order(tmp_path):
    config = NgspiceCosimConfig((), (
        NgspiceD2AChannel("z", "Vz", "voltage"),
        NgspiceD2AChannel("a", "Va", "voltage"),
    ), Fraction(1, 100), 1.0)
    adapter, fake, _, _ = setup(tmp_path, config=config)
    adapter.deck.write_text(
        "Vz a 0 dc 0 external\nVa b 0 dc 0 external\nR1 a b 1k\nC1 b 0 1u\n.tran 0.01 1\n.end\n",
        encoding="utf-8",
    )
    bindings = (D2ABinding("z-id", "z", "z", ((0, 0.0),)),
                D2ABinding("a-id", "a", "a", ((0, 0.0),)))
    adapter.initialize((), bindings)
    adapter.apply_updates(Fraction(0), (
        D2AUpdate("a-id", "a", 2.0), D2AUpdate("z-id", "z", 1.0),
    ))
    assert [binding.source_name for binding in fake.sources] == ["Vz", "Va"]
    assert [binding.value_at(0.0) for binding in fake.sources] == [1.0, 2.0]


def test_reevaluate_preserves_physical_time(tmp_path):
    adapter, _, a2d, d2a = setup(tmp_path, points=((0.125, {"v(out)": 0.0}),))
    adapter.initialize(a2d, d2a)
    adapter.advance(Fraction(1, 4))
    arrival = adapter.reevaluate(Fraction.from_float(0.125))
    assert arrival.time == Fraction.from_float(0.125)


def test_callback_time_uses_exact_binary_fraction(tmp_path):
    adapter, _, a2d, d2a = setup(tmp_path, points=((0.1, {"v(out)": 1.2}),))
    adapter.initialize(a2d, d2a)
    assert adapter.advance(Fraction(1)).time == Fraction.from_float(0.1)


def test_wall_clock_timeout_is_terminal(tmp_path):
    config = NgspiceCosimConfig(
        (NgspiceA2DConfig("sense", "out", 1.0, 0.2),),
        (NgspiceD2AChannel("drive", "Vdrive", "voltage"),),
        Fraction(1, 100), 0.01,
    )
    adapter, fake, a2d, d2a = setup(tmp_path, config=config)
    adapter.initialize(a2d, d2a)
    original_command = fake.command

    def slow_resume(command):
        if command == "resume":
            time.sleep(0.05)
        else:
            original_command(command)

    fake.command = slow_resume
    with pytest.raises(CosimError, match="timeout"):
        adapter.advance(Fraction(1))
    with pytest.raises(CosimError, match="terminal"):
        adapter.advance(Fraction(1))


def test_unmatched_bridge_or_channel_fails_before_run(tmp_path):
    adapter, fake, a2d, d2a = setup(tmp_path)
    with pytest.raises(CosimError, match="A2D"):
        adapter.initialize((A2DBinding("wrong", "clk", "sense"),), d2a)
    assert "bg_run" not in fake.commands


def test_direct_external_feedthrough_is_rejected(tmp_path):
    adapter, fake, _, d2a = setup(tmp_path)
    adapter.deck.write_text(
        "Vdrive in 0 dc 0 external\nR1 in out 1k\nC1 in 0 1u\n.tran 0.01 1\n.end\n",
        encoding="utf-8",
    )
    config = NgspiceCosimConfig(
        (NgspiceA2DConfig("sense", "in", 1.0),),
        (NgspiceD2AChannel("drive", "Vdrive", "voltage"),),
        Fraction(1, 100), 1.0,
    )
    adapter = NgspiceAnalogAdapter(adapter.deck, config,
                                   library_factory=lambda path, *, callbacks: fake)
    with pytest.raises(CosimError, match="direct external-source feedthrough"):
        adapter.initialize((A2DBinding("sense", "clk", "sense"),), d2a)
    assert "resume" not in fake.commands


def test_osdi_loaded_before_transient(tmp_path):
    model = tmp_path / 'model.osdi'
    model.write_bytes(b'fixture')
    adapter, fake, a2d, d2a = setup(tmp_path)
    adapter = NgspiceAnalogAdapter(adapter.deck, adapter.config,
        library_factory=adapter._library_factory, model_path=model)
    adapter.initialize(a2d, d2a)
    assert fake.commands[0].startswith('osdi ')
    assert '"' not in fake.commands[0]
    adapter.close()


def test_advance_releases_completed_command_history_after_resume(tmp_path):
    adapter, fake, a2d, d2a = setup(tmp_path, points=((0.125, {"v(out)": 0.0}),))
    completed = []
    fake.clear_command_history = lambda: completed.append(tuple(fake.commands))
    adapter.initialize(a2d, d2a)
    adapter.advance(Fraction(1, 8))
    assert len(completed) == 1
    assert completed[0][-1] == "resume"


def test_ideal_source_observation_updates_at_same_time(tmp_path):
    config = NgspiceCosimConfig(
        (NgspiceA2DConfig('sense', 'out', .9, observation='ideal_source'),),
        (NgspiceD2AChannel('drive', 'Vdrive', 'voltage'),), Fraction(1,100), 1.0)
    adapter, fake, a2d, d2a = setup(tmp_path, config=config)
    adapter.deck.write_text('Vdrive out 0 dc 0 external\n.tran .01 1\n.end\n')
    assert adapter.initialize(a2d,d2a).notifications[0].value == 0
    adapter.apply_updates(Fraction(0),(D2AUpdate('drive','drive',1.8),))
    assert adapter.reevaluate(Fraction(0)).notifications[0].value == 1
    assert not adapter.reevaluate(Fraction(0)).notifications
    adapter.apply_updates(Fraction(0),(D2AUpdate('drive','drive',0.0),))
    assert adapter.reevaluate(Fraction(0)).notifications[0].value == 0


@pytest.mark.parametrize('cards', [
    'Vdrive out ref dc 0 external\nRref ref 0 1',
    'Vdrive out 0 dc 0 external\nVother out 0 0',
    'Vdrive out 0 dc 0 external\nEother out 0 in 0 1',
    'Vdrive in 0 dc 0 external\nR1 in out 1',
])
def test_ideal_source_observation_rejects_ambiguous_topology(tmp_path,cards):
    config = NgspiceCosimConfig(
        (NgspiceA2DConfig('sense','out',.9,observation='ideal_source'),),
        (NgspiceD2AChannel('drive','Vdrive','voltage'),), Fraction(1,100), 1.0)
    adapter, fake, a2d, d2a = setup(tmp_path,config=config)
    adapter.deck.write_text(cards+'\n.tran .01 1\n.end\n')
    with pytest.raises(CosimError,match='ideal-source'):
        adapter.initialize(a2d,d2a)


def test_model_output_observation_requires_bound_contribution(tmp_path):
    config = NgspiceCosimConfig(
        (NgspiceA2DConfig('sense','out',.9,observation='model_output'),),
        (), Fraction(1,100), 1.0)
    adapter, fake, a2d, _ = setup(tmp_path,config=config)
    with pytest.raises(CosimError,match='validated voltage contribution'):
        adapter.initialize(a2d,())


def test_model_output_observation_follows_both_clock_polarities(tmp_path):
    config = NgspiceCosimConfig(
        (NgspiceA2DConfig('sense','out',.9,observation='model_output'),),
        (), Fraction(1,100), 1.0, model_output_nodes=('out',))
    adapter, fake, a2d, _ = setup(tmp_path,config=config,
        points=((0.0,{'v(out)':0.0}),(.01,{'v(out)':1.8}),(.02,{'v(out)':0.0})))
    model=tmp_path/'model.osdi';model.write_bytes(b'fake OSDI')
    adapter.model_path=model
    adapter.deck.write_text('.model af_instance af_model\nN1 out af_instance\n.tran .01 1\n.end\n')
    assert adapter.initialize(a2d,()).notifications[0].value==0
    assert adapter.advance(Fraction(1,10)).notifications[0].value==1
    assert adapter.advance(Fraction(1,10)).notifications[0].value==0


def test_ideal_source_observation_rejects_hidden_deck_topology(tmp_path):
    config = NgspiceCosimConfig(
        (NgspiceA2DConfig('sense','out',.9,observation='ideal_source'),),
        (NgspiceD2AChannel('drive','Vdrive','voltage'),), Fraction(1,100), 1.0)
    adapter, fake, a2d, d2a = setup(tmp_path,config=config)
    adapter.deck.write_text('Vdrive out 0 dc 0 external\n.include hidden.cir\n.tran .01 1\n.end\n')
    with pytest.raises(CosimError,match='self-contained'):
        adapter.initialize(a2d,d2a)


def test_model_observation_proof_snapshots_mutable_input():
    output_nodes=['out'];input_nodes=['data']
    config=NgspiceCosimConfig((),(),Fraction(1,100),1.0,
        model_output_nodes=output_nodes,model_input_nodes=input_nodes)
    output_nodes.append('untrusted');input_nodes.clear()
    assert config.model_output_nodes==('out',)
    assert config.model_input_nodes==('data',)


@pytest.mark.parametrize('initial,final,value',[(0.0,1.8,1),(1.8,0.0,0)])
def test_crossing_at_exact_requested_float_endpoint_keeps_rational_time(tmp_path,initial,final,value):
    limit=Fraction(195,10**9)
    native_time=float(limit)
    assert Fraction.from_float(native_time)>limit
    adapter,fake,a2d,d2a=setup(tmp_path,points=((0.0,{'v(out)':initial}),
                                              (native_time,{'v(out)':final})))
    adapter.initialize(a2d,d2a)
    arrival=adapter.advance(limit)
    assert arrival.time==limit
    assert [(n.bridge_id,n.value) for n in arrival.notifications]==[('sense',value)]
    assert adapter._last_time==limit


def test_neighboring_native_crossing_is_not_grouped_into_requested_endpoint(tmp_path):
    import math
    limit=Fraction(195,10**9)
    native_time=math.nextafter(float(limit),math.inf)
    adapter,_,a2d,d2a=setup(tmp_path,points=((native_time,{'v(out)':1.8}),))
    adapter.initialize(a2d,d2a)
    with pytest.raises(CosimError,match='past requested limit'):
        adapter.advance(limit)


@pytest.mark.parametrize('reading', ['valid','missing','duplicate','mismatch'])
def test_solver_audit_after_time_zero(tmp_path,reading):
    from dataclasses import replace
    from amsforge.backends.ngspice.solver_profile import NgspiceSolverPrecision
    adapter,fake,a2d,d2a=setup(tmp_path)
    adapter.config=replace(adapter.config,solver_precision=NgspiceSolverPrecision(1e-6,1e-12,1e-9))
    def capture(command):
        assert command=='option'
        assert adapter._accepted_time==Fraction(0)
        lines=('stdout reltol = 1e-6','stdout abstol = 1e-12','stdout vntol = 1e-9')
        if reading=='missing': return lines[:2]
        if reading=='duplicate': return lines+lines
        if reading=='mismatch': return ('stdout reltol = 1e-3',*lines[1:])
        return lines
    fake.command_messages=capture
    if reading!='valid':
        with pytest.raises(CosimError): adapter.initialize(a2d,d2a)
        assert adapter._terminal and adapter._closed
    else:
        assert adapter.initialize(a2d,d2a).time==Fraction(0)
        assert adapter.solver_observed_options==dict(reltol=1e-6,abstol=1e-12,vntol=1e-9)
        assert b'.options reltol=' in adapter.runtime_deck_bytes
        assert b'stdout vntol = 1e-9\n' in adapter.solver_readback_bytes
    assert not any(c.startswith(('resume','reset')) for c in fake.commands)


def test_d2a_loads_the_exact_absolute_path_verified(tmp_path, monkeypatch):
    from dataclasses import replace
    monkeypatch.chdir(tmp_path)
    library = tmp_path / 'libngspice.so'
    library.write_bytes(b'qualified fake native binary')
    adapter, fake, a2d, d2a = setup(tmp_path)
    adapter.config = replace(adapter.config, library_path=Path('libngspice.so'))
    verified = []
    loaded = []
    def verify(path):
        verified.append(path)
        return {'capability': 'external-discontinuity-v1'}
    def factory(path, *, callbacks):
        loaded.append(path)
        fake.callbacks = callbacks
        return fake
    monkeypatch.setattr(adapter_module, 'verify_discontinuity_capability', verify)
    adapter._library_factory = factory
    adapter.initialize(a2d, d2a)
    assert verified == loaded == [library.resolve()]


def test_streamed_endpoint_and_neighbor_keep_distinct_exact_times(tmp_path, monkeypatch):
    import json
    import math
    from amsforge.runtime.trace_sink import TraceSink
    adapter, _, a2d, d2a = setup(tmp_path)
    from dataclasses import replace
    library = tmp_path / 'libngspice.so'
    library.write_bytes(b'fake native file')
    adapter.config = replace(adapter.config, library_path=library)
    monkeypatch.setattr(adapter_module, 'verify_storage_capability', lambda path: {})
    sink = TraceSink(tmp_path)
    adapter._observation_sink = sink
    adapter._retained_keys = {'v(out)'}
    adapter.initialize(a2d, d2a)
    endpoint = Fraction(1, 10)
    adapter._sync_limit = endpoint
    payload = {'out': 1.25}
    adapter._on_data(.1, payload)
    payload['out'] = 99.
    neighbor = math.nextafter(.1, math.inf)
    adapter._on_data(neighbor, {'out': 1.5})
    adapter._sync_limit = Fraction(1, 5)
    adapter._on_data(.2, {'out': 1.75})
    records = [json.loads(line) for line in sink.finish().read_text().splitlines()]
    assert records[1] == {'time': {'numerator': 1, 'denominator': 10}, 'voltages': {'v(out)': 1.25}}
    assert records[2]['time'] == {'numerator': 7205759403792795, 'denominator': 72057594037927936}
    assert records[3] == {'time': {'numerator': 1, 'denominator': 5}, 'voltages': {'v(out)': 1.75}}
    adapter.close()


def test_streamed_same_float_callback_cannot_regress_rational_pause(tmp_path, monkeypatch):
    import json
    from dataclasses import replace
    from amsforge.runtime.trace_sink import TraceSink
    adapter, _, _, _ = setup(tmp_path, config=NgspiceCosimConfig((), (), Fraction(1, 100), 1.0))
    library = tmp_path / 'libngspice.so'
    library.write_bytes(b'fake native file')
    adapter.config = replace(adapter.config, library_path=library)
    monkeypatch.setattr(adapter_module, 'verify_storage_capability', lambda path: {})
    sink = TraceSink(tmp_path)
    adapter._observation_sink = sink
    adapter._retained_keys = {'v(out)'}
    adapter.initialize((), ())
    adapter._sync_limit = Fraction(1, 3)
    adapter._on_data(1 / 3, {'v(out)': 1.})
    adapter._sync_limit = None
    # The same native double is below the exact rational accepted pause.
    adapter._on_data(1 / 3, {'v(out)': 99.})
    records = [json.loads(line) for line in sink.finish().read_text().splitlines()]
    assert records == [
        {'time': {'numerator': 0, 'denominator': 1}, 'voltages': {'v(out)': 0.}},
        {'time': {'numerator': 1, 'denominator': 3}, 'voltages': {'v(out)': 1.}},
    ]
    assert adapter._last_time == Fraction(1, 3)
    adapter.close()


def model_adapter(tmp_path, *, points=(), hysteresis=.2):
    from tests.backend.crossing_evidence import capability
    config = NgspiceCosimConfig((NgspiceA2DConfig('sense', 'out', .9, hysteresis,
        observation='model_output'),), (), Fraction(1, 100), 1., model_output_nodes=('out',))
    adapter, fake, a2d, _ = setup(tmp_path, points=points, config=config)
    model=tmp_path/'model.osdi';model.write_bytes(b'fake OSDI');adapter.model_path=model
    adapter.deck.write_text('.model af_instance af_model\nN1 out af_instance\n.tran .01 1\n.end\n')
    return adapter, fake, a2d


def test_model_output_arms_both_trips_only_before_positive_advances(tmp_path, monkeypatch):
    from tests.backend.crossing_evidence import capability
    monkeypatch.setattr(adapter_module, 'verify_crossing_capability', lambda path: capability(), raising=False)
    adapter, fake, a2d = model_adapter(tmp_path, points=((.01, {'v(out)': 1.8}), (.02, {'v(out)': 0.})))
    armed=[]
    fake.configure_crossings=lambda rows: armed.append(rows)
    adapter.initialize(a2d, ())
    assert not armed
    adapter.reevaluate(Fraction(0))
    assert not armed
    first=adapter.advance(Fraction(1, 10))
    assert first.notifications[0].value==1
    assert armed==[(('out', 1., 1, 1e-16),)]
    second=adapter.advance(Fraction(1, 10))
    assert second.notifications[0].value==0
    assert armed[-1]==(('out', .8, -1, 1e-16),)


def test_zero_hysteresis_rearms_strictly_below_an_equal_threshold(tmp_path):
    adapter, fake, a2d = model_adapter(tmp_path, points=(
        (0., {'v(out)': .9}), (.1, {'v(out)': .899}),
        (.2, {'v(out)': .9}), (.3, {'v(out)': .899}),
    ), hysteresis=0.)
    adapter.initialize(a2d, ())

    falling = adapter.advance(Fraction(1, 10))
    rising = adapter.advance(Fraction(1, 5))
    falling_again = adapter.advance(Fraction(3, 10))

    assert [item.value for item in falling.notifications] == [0]
    assert [item.value for item in rising.notifications] == [1]
    assert [item.value for item in falling_again.notifications] == [0]
    stop_commands = [command for command in fake.commands
                     if command.startswith("stop when v(out)")]
    threshold = f"{.9:.17g}"
    assert stop_commands == [
        f"stop when v(out) < {threshold}",
        f"stop when v(out) >= {threshold}",
        f"stop when v(out) < {threshold}",
    ]
    assert fake.crossings == [
        (("out", .9, -1, 1e-16),),
        (("out", .9, 1, 1e-16),),
        (("out", .9, -1, 1e-16),),
    ]


def test_model_output_requires_verified_capability_before_loading(tmp_path, monkeypatch):
    from amsforge.backends.ngspice.shared import NgspiceLibraryError
    def reject(path):raise NgspiceLibraryError('crossing capability missing')
    monkeypatch.setattr(adapter_module, 'verify_crossing_capability', reject, raising=False)
    adapter, fake, a2d = model_adapter(tmp_path)
    with pytest.raises(CosimError, match='crossing capability'):
        adapter.initialize(a2d, ())
    assert not fake.commands and fake.callbacks is None
    with pytest.raises(CosimError, match='terminal'):adapter.advance(Fraction(1, 10))


@pytest.mark.parametrize('missing', [False, True])
def test_model_output_registration_failure_is_terminal(tmp_path, monkeypatch, missing):
    from tests.backend.crossing_evidence import capability
    monkeypatch.setattr(adapter_module, 'verify_crossing_capability', lambda path: capability(), raising=False)
    adapter, fake, a2d = model_adapter(tmp_path)
    if missing:
        fake.configure_crossings=None
    else:
        def reject(rows):raise RuntimeError('native crossing rejected')
        fake.configure_crossings=reject
    adapter.initialize(a2d, ())
    with pytest.raises(CosimError, match='crossing') as error:
        adapter.advance(Fraction(1, 10))
    assert error.value.bridge_ids==('sense',) and error.value.time==0
    assert fake.closed and 'resume' not in fake.commands
    with pytest.raises(CosimError, match='terminal'):adapter.advance(Fraction(1, 10))


def test_model_output_evidence_snapshots_verified_identity(tmp_path, monkeypatch):
    from tests.backend.crossing_evidence import capability, evidence
    cap=capability()
    monkeypatch.setattr(adapter_module, 'verify_crossing_capability', lambda path: cap, raising=False)
    adapter, fake, a2d=model_adapter(tmp_path)
    adapter.initialize(a2d, ())
    expected=evidence(bridge_id='sense', node='out', hysteresis=.2)
    cap['configure_args'].clear()
    assert adapter.crossing_refinement_evidence==expected
    adapter.crossing_refinement_evidence['endpoints'].clear()
    assert adapter.crossing_refinement_evidence==expected


def test_multiple_model_outputs_arm_independent_schmitt_states(tmp_path):
    config=NgspiceCosimConfig((NgspiceA2DConfig('sense', 'out', .9, .2, observation='model_output'),
        NgspiceA2DConfig('second', 'aux', .5, .1, observation='model_output')), (), Fraction(1,100), 1.,
        model_output_nodes=('out','aux'))
    adapter, fake, a2d, _=setup(tmp_path, config=config)
    fake.vector_names=('time','v(out)','v(aux)')
    fake.points=[(0., {'v(out)':0., 'v(aux)':1.8}), (.01, {'v(out)':1.8, 'v(aux)':0.})]
    model=tmp_path/'model.osdi';model.write_bytes(b'fake OSDI');adapter.model_path=model
    adapter.deck.write_text('.model af_instance af_model\nN1 out aux af_instance\n.tran .01 1\n.end\n')
    adapter.initialize(a2d+(A2DBinding('second','second','second'),), ())
    arrival=adapter.advance(Fraction(1,10))
    assert [(n.bridge_id,n.value) for n in arrival.notifications]==[('sense',1),('second',0)]
    assert fake.crossings==[(('out',1.,1,1e-16),('aux',.45,-1,1e-16))]
