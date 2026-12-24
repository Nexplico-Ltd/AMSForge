# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
from fractions import Fraction
import math
import os
import pytest


def test_recorded_rc_snapshots_preserve_physical_values(tmp_path):
    from amsforge.backends.ngspice.cosim_adapter import NgspiceAnalogAdapter
    from amsforge.backends.ngspice.cosim_config import NgspiceCosimConfig,NgspiceD2AChannel
    from amsforge.backends.ngspice.mixed_simulate import _library_path
    from amsforge.backends.ngspice.probe_recording import VoltageRecordingBinding
    from tests.backend.run_ngspice_storage_probe import _native_length
    try:library=_library_path()
    except Exception:
        if os.environ.get('AMSFORGE_REQUIRE_NGSPICE_COSIM')=='1':pytest.fail('required shared library unavailable')
        pytest.skip('pinned shared library unavailable')
    deck=tmp_path/'rc.cir'
    deck.write_text('RC recording\nVdrive in 0 dc 0 external\nR1 in out 1000\nC1 out 0 1e-9\n.options reltol=1e-6 abstol=1e-12 vntol=1e-9 method=trap\n.tran 1e-8 2e-6\n.end\n')
    results=[]
    for recording in (False,True):
        rows=[]
        options={} if not recording else {'on_probe_observation':rows.append,'probe_bindings':(VoltageRecordingBinding('signal','out','capacitor_state'),)}
        adapter=NgspiceAnalogAdapter(deck,NgspiceCosimConfig((),(NgspiceD2AChannel('drive','Vdrive','voltage'),),Fraction(1,10**8),30.,library),
                                     observation_nodes=('out',),bounded_callbacks=True,**options)
        values=[]
        try:
            from amsforge.runtime.cosim_contracts import D2ABinding,D2AUpdate
            adapter.initialize((),(D2ABinding('drive','drive','drive',((0,0.),(1,1.))),))
            start=Fraction(1,10**9)
            assert adapter.advance(start).time==start
            adapter.apply_updates(start,(D2AUpdate('drive','drive',1.),))
            for time in (Fraction(1,10**7),Fraction(1,10**6),Fraction(2,10**6)):
                assert adapter.advance(time).time==time
                value=adapter.voltage_at('out',time)
                values.append(value)
                expected=-math.expm1(-float(time-start)/1e-6)
                assert abs(value-expected)<=1e-6+1e-4*abs(expected)
                assert _native_length(adapter)==1
                if recording:adapter.probe_sample_at(time)
            assert adapter.sample_history==()
            if recording:
                assert any(row.acquisition=='accepted_analog' for row in rows)
                assert len([row for row in rows if row.acquisition=='requested_analog'])==3
        finally:adapter.close()
        results.append(values)
    assert results[0]==results[1]


def test_recorded_model_output_preserves_source_cross_and_discontinuity(tmp_path,monkeypatch):
    from dataclasses import replace
    from amsforge.backends.ngspice.cosim_adapter import NgspiceAnalogAdapter
    from amsforge.backends.ngspice.probe_recording import VoltageRecordingBinding
    from tests.backend import test_ngspice_source_cross_physical as physical
    from tests.backend.cdr_vco_probe import require_tools
    require_tools()
    reports=[]
    for recording in (False,True):
        folder=tmp_path/('recorded' if recording else 'baseline');folder.mkdir()
        arrivals=[]
        counts={'accepted_analog':0}
        def observe(row):
            time=Fraction.from_float(float.fromhex(row.native_time_hex))
            start=Fraction(1,10**10)
            expected=float(time)*1e9 if time<=start else .1+float(time-start)*1.1e9
            assert abs(row.value-expected)<1e-9
            counts[row.acquisition]+=1
        class Adapter(NgspiceAnalogAdapter):
            def __init__(self,deck,config,**options):
                options.update(bounded_callbacks=True,observation_nodes=('phase',))
                if recording:
                    options.update(on_probe_observation=observe,
                        probe_bindings=(VoltageRecordingBinding('phase','phase','model_output'),))
                super().__init__(deck,config,**options)
            def advance(self,time):
                arrival=super().advance(time)
                voltage=self.voltage_at('phase',arrival.time)
                start=Fraction(1,10**10)
                expected=float(arrival.time)*1e9 if arrival.time<=start else .1+float(arrival.time-start)*1.1e9
                assert abs(voltage-expected)<1e-9
                arrivals.append((arrival,voltage))
                return arrival
            def close(self):
                if recording:assert self.sample_history==()
                super().close()
        monkeypatch.setattr(physical,'NgspiceAnalogAdapter',Adapter)
        physical.test_source_cross_survives_d2a_discontinuity(folder)
        if recording:assert counts['accepted_analog']>1
        reports.append(arrivals)
    assert reports[0]==reports[1]
