# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Compiled clock trips resolve before nearby exact event boundaries."""
from fractions import Fraction
import json
import math
import os
from pathlib import Path

import pytest

from .cdr_vco_probe import compile_probe, source
from amsforge.backends.ngspice.cosim_adapter import NgspiceAnalogAdapter
from amsforge.backends.ngspice.cosim_config import NgspiceA2DConfig, NgspiceCosimConfig
from amsforge.runtime.cosim_contracts import A2DBinding


@pytest.mark.parametrize('initial,direction,level', [(.6, 1, 1), (.1, -1, 0)])
@pytest.mark.parametrize('offset_fs', [-50, 50])
def test_compiled_clock_trip_preserves_nearby_event_order(tmp_path, initial, direction, level, offset_fs):
    model, binary = compile_probe(tmp_path, source(frequency=1e9, initial=initial))
    library = os.environ.get('AMSFORGE_NGSPICE_SHARED_LIBRARY')
    if not library:
        if os.environ.get('AMSFORGE_REQUIRE_NGSPICE_COSIM') == '1':
            pytest.fail('required shared library unavailable')
        pytest.skip('shared library unavailable')
    deck = tmp_path/'clock.cir'
    deck.write_text('Compiled clock crossing\n.model af_instance af_model\n'
        'Vcontrol ctl 0 dc 0\nN1 ctl phase clk af_instance\n.tran 1p 2n\n.end\n')
    config = NgspiceCosimConfig((NgspiceA2DConfig('clock', 'clk', .9, observation='model_output'),),
        (), Fraction(1, 10**12), 120., Path(library), model_output_nodes=('phase', 'clk'))
    observations = []
    adapter = NgspiceAnalogAdapter(deck, config, model_path=binary,
        observation_sink=observations, observation_nodes=('phase', 'clk'))
    root = Fraction(4, 10**10)
    boundary = root+Fraction(offset_fs, 10**15)
    try:
        adapter.initialize((A2DBinding('clock', 'clock', 'clock'),), ())
        native = adapter._library
        assert native._clear_crossings()
        for node, threshold, sense, resolution in (
            (b'missing', .9, direction, 1e-16), (b'0', .9, direction, 1e-16),
            (b'clk', .9, -direction, 1e-16), (b'clk', .9, 0, 1e-16),
            (b'clk', float('nan'), direction, 1e-16), (b'clk', .9, direction, 0.),
        ):
            assert not native._add_crossing(node, threshold, sense, resolution)
        # Rejected registrations leave every slot available.
        for _ in range(64):
            assert native._add_crossing(b'clk', .9, direction, 1e-16)
        assert not native._add_crossing(b'clk', .9, direction, 1e-16)
        native.configure_crossings((('clk', .9, direction, 1e-16),))
        arrival = adapter.advance(boundary)
        if offset_fs < 0:
            assert arrival.time == boundary and not arrival.notifications
            arrival = adapter.advance(root+Fraction(50, 10**15))
        assert len(arrival.notifications) == 1
        assert arrival.notifications[0].value == level
        assert abs(arrival.time-root) <= Fraction(1, 10**16)
        assert arrival.time < root+Fraction(50, 10**15)
        for row in observations:
            time = float(Fraction(**row['time']))
            actual = row['voltages']['v(phase)']
            expected = (initial+1e9*time) % 1.
            error = abs(actual-expected)
            assert min(error, abs(1.-error)) < 1e-9
        times = [Fraction(**row['time']) for row in observations]
        assert times == sorted(times)
    finally:
        adapter.close()
        (tmp_path/'observations.json').write_text(json.dumps(observations, indent=2)+'\n')


def test_compiled_two_clock_trips_return_earliest_arrivals(tmp_path):
    text='''module top(control,phase_a,phase_b,clock_a,clock_b);
    input control; output phase_a,phase_b,clock_a,clock_b;
    electrical control,phase_a,phase_b,clock_a,clock_b; real a,b;
    analog begin
      a=idtmod(1e9,0.6,1.0); b=idtmod(1e9,0.60002,1.0);
      V(phase_a)<+a; V(phase_b)<+b;
      V(clock_a)<+0.9+0.9*(a<0.5 ? 1.0 : -1.0);
      V(clock_b)<+0.9+0.9*(b<0.5 ? 1.0 : -1.0);
    end endmodule'''
    _, binary=compile_probe(tmp_path, text)
    deck=tmp_path/'clocks.cir'
    deck.write_text('Two clocks\n.model af_instance af_model\nVcontrol ctl 0 0\n'
                    'N1 ctl phase_a phase_b clock_a clock_b af_instance\n.tran 1p 2n\n.end\n')
    config=NgspiceCosimConfig(tuple(NgspiceA2DConfig(n,n,.9,observation='model_output')
        for n in ('clock_a','clock_b')), (), Fraction(1,10**12),120.,
        Path(os.environ['AMSFORGE_NGSPICE_SHARED_LIBRARY']),
        model_output_nodes=('phase_a','phase_b','clock_a','clock_b'))
    rows=[]
    adapter=NgspiceAnalogAdapter(deck,config,model_path=binary,observation_sink=rows,
                                observation_nodes=('phase_a','phase_b'))
    try:
        adapter.initialize(tuple(A2DBinding(n,n,n) for n in ('clock_a','clock_b')), ())
        for cycle in range(3):
            for name,root in (('clock_b',Fraction(39998,10**14)), ('clock_a',Fraction(4,10**10))):
                root+=Fraction(cycle,2*10**9)
                arrival=adapter.advance(Fraction(19,10**10))
                assert [(n.bridge_id,n.value) for n in arrival.notifications]==[(name,1-cycle%2)]
                assert abs(arrival.time-root)<=Fraction(1,10**16)
        assert all(Fraction(**a['time'])<=Fraction(**b['time']) for a,b in zip(rows,rows[1:]))
        for row in rows:
            t=float(Fraction(**row['time']))
            for name,initial in (('a',.6),('b',.60002)):
                error=abs(row['voltages'][f'v(phase_{name})']-(initial+1e9*t)%1.)
                assert min(error,abs(1.-error))<1e-9
    finally:
        adapter.close()
        (tmp_path/'observations.json').write_text(json.dumps(rows,indent=2)+'\n')


def test_compiled_zero_hysteresis_accepts_equal_initial_and_rearm_state(tmp_path):
    text='''module top(clock);
    output clock; electrical clock; real phase;
    analog begin
      phase=idtmod(1e9,0.5,1.0);
      V(clock)<+0.9+(phase-0.5);
    end endmodule'''
    _, binary=compile_probe(tmp_path, text)
    library=os.environ.get('AMSFORGE_NGSPICE_SHARED_LIBRARY')
    if not library:
        if os.environ.get('AMSFORGE_REQUIRE_NGSPICE_COSIM')=='1':
            pytest.fail('required shared library unavailable')
        pytest.skip('shared library unavailable')
    deck=tmp_path/'equal-threshold.cir'
    deck.write_text('Equal threshold monitor\n.model af_instance af_model\n'
        'N1 clk af_instance\n.tran 1p 2n\n.end\n')
    config=NgspiceCosimConfig((NgspiceA2DConfig('clock','clk',.9,0.,
        observation='model_output'),),(),Fraction(1,10**12),120.,Path(library),
        model_output_nodes=('clk',))
    adapter=NgspiceAnalogAdapter(deck,config,model_path=binary,
        observation_nodes=('clk',))
    try:
        initial=adapter.initialize((A2DBinding('clock','clock','clock'),),())
        assert [(event.bridge_id,event.value) for event in initial.notifications]==[('clock',1)]
        arrivals=[adapter.advance(Fraction(2,10**9)) for _ in range(3)]
        assert [[event.value for event in arrival.notifications] for arrival in arrivals]==[
            [0],[1],[0]]
        expected=(Fraction(5,10**10),Fraction(1,10**9),Fraction(15,10**10))
        assert all(abs(arrival.time-root)<=Fraction(1,10**16)
                   for arrival,root in zip(arrivals,expected)), [a.time for a in arrivals]
    finally:
        adapter.close()


@pytest.mark.parametrize('initial,level', [(.6,1),(.1,0)])
def test_legacy_clock_trip_conflates_close_event_boundary(tmp_path, monkeypatch, initial, level):
    legacy=os.environ.get('AMSFORGE_NGSPICE_LEGACY_CROSSING_LIBRARY')
    if not legacy:pytest.skip('legacy crossing binary selected only for negative characterization')
    from amsforge.backends.ngspice import cosim_adapter as module
    monkeypatch.setattr(module,'verify_crossing_capability',lambda path:{'legacy_characterization':True})
    class LegacyAdapter(NgspiceAnalogAdapter):
        def _arm_crossings(self):pass
    _,binary=compile_probe(tmp_path,source(frequency=1e9,initial=initial))
    deck=tmp_path/'legacy.cir';deck.write_text('Legacy clock\n.model af_instance af_model\n'
        'Vcontrol ctl 0 dc 0\nN1 ctl phase clk af_instance\n.tran 1p 2n\n.end\n')
    config=NgspiceCosimConfig((NgspiceA2DConfig('clock','clk',.9,observation='model_output'),),
        (),Fraction(1,10**12),120.,Path(legacy),model_output_nodes=('phase','clk'))
    adapter=LegacyAdapter(deck,config,model_path=binary)
    boundary=Fraction(4,10**10)+Fraction(50,10**15)
    try:
        adapter.initialize((A2DBinding('clock','clock','clock'),), ())
        arrival=adapter.advance(boundary)
        # The old first-sample route groups this physically earlier trip with data.
        assert arrival.time==boundary
        assert [(n.bridge_id,n.value) for n in arrival.notifications]==[('clock',level)]
    finally:adapter.close()
