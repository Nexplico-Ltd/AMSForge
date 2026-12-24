# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Physical RC snapshot acceptance in the pinned shared-library runtime."""
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path
import sys
import tempfile
import resource
from amsforge.backends.ngspice.cosim_adapter import NgspiceAnalogAdapter
from amsforge.backends.ngspice.cosim_config import NgspiceA2DConfig,NgspiceD2AChannel,NgspiceCosimConfig,NgspiceSampledRealChannel
from amsforge.backends.ngspice.mixed_simulate import _library_path
from amsforge.runtime.cosim_contracts import A2DBinding,D2ABinding,D2AUpdate
from amsforge.runtime.sampled_voltage import SampledRealBinding
from amsforge.runtime.physical_time import time_record


def run(*, streamed=False, library_path=None):
    library=Path(library_path) if library_path is not None else _library_path()
    with tempfile.TemporaryDirectory() as folder:
        deck=Path(folder)/'ramp.cir'
        deck.write_text('RC snapshot\nVdrive in 0 dc 0 external\nR1 in out 1000\nC1 out 0 1e-9\n.options reltol=1e-6 abstol=1e-12 vntol=1e-9 method=trap\n.tran 1e-11 2e-6\n.end\n')
        config=NgspiceCosimConfig((NgspiceA2DConfig('sense','out',0.5),),
          (NgspiceD2AChannel('drive','Vdrive','voltage'),),Fraction(1,10**11),30.,library,
          (NgspiceSampledRealChannel('control','out'),))
        sink=None
        if streamed:
            from amsforge.runtime.trace_sink import TraceSink
            sink=TraceSink(Path(folder))
        adapter=NgspiceAnalogAdapter(deck,config,observation_sink=sink,observation_nodes=('out',))
        adapter.configure_samples((SampledRealBinding('sample','sample','control'),))
        a2d=(A2DBinding('sense','clk','sense'),)
        d2a=(D2ABinding('drive','drive','drive',((0,0.),(1,1.))),)
        rows=[]
        lengths=[]
        endpoints=[]
        fall_detected=False
        def record_storage():
            if streamed:
                from tests.backend.run_ngspice_storage_probe import _native_length
                length=_native_length(adapter)
                lengths.append(length)
                assert length==1,length
        try:
            adapter.initialize(a2d,d2a)
            assert adapter.sample_at(Fraction(0))[0].value==0.0
            record_storage()
            for start in ((Fraction(1,10**9),Fraction(3,10**9)) if streamed else (Fraction(1,10**9),)):
                settled=adapter.advance(start)
                assert settled.time==start and adapter.sample_at(start)[0].value==0.0
                endpoints.append({'requested':time_record(start),'observed':time_record(settled.time)})
                record_storage()
            adapter.apply_updates(start,(D2AUpdate('drive','drive',1.),))
            arrival=adapter.advance(Fraction(1,10**6))
            assert arrival.notifications and arrival.time<Fraction(1,10**6)
            record_storage()
            rise_detected=any(notification.value==1 for notification in arrival.notifications)
            assert rise_detected
            voltage=adapter.sample_at(arrival.time)[0].value
            expected=-math.expm1(-float(arrival.time-start)/1e-6)
            assert abs(voltage-expected)<=1e-6+1e-4*abs(expected),(voltage,expected)
            snapshot=adapter.sample_at(arrival.time)
            adapter.apply_updates(arrival.time,(D2AUpdate('drive','drive',0.),))
            adapter.reevaluate(arrival.time)
            assert adapter.sample_at(arrival.time)==snapshot
            snapshot_preserved=True
            rows.append({'time':time_record(arrival.time),'voltage':voltage,'expected':expected})
            changed=arrival.time
            # A falling threshold may occur before the requested stop.
            for _ in range(3):
                arrival=adapter.advance(Fraction(2,10**6))
                record_storage()
                fall_detected=fall_detected or any(notification.value==0 for notification in arrival.notifications)
                measured=adapter.sample_at(arrival.time)[0].value
                expected=voltage*math.exp(-float(arrival.time-changed)/1e-6)
                assert abs(measured-expected)<=1e-6+1e-4*abs(expected),(measured,expected)
                rows.append({'time':time_record(arrival.time),'voltage':measured,'expected':expected})
                if arrival.time==Fraction(2,10**6):break
            assert arrival.time==Fraction(2,10**6)
            assert fall_detected
            capability=adapter.storage_capability
            empty_history=adapter.sample_history==()
            if streamed:
                assert empty_history and adapter._samples==[]
                sink.finish()
        finally:
            adapter.close()
            if sink is not None:sink.abort()
    return {'samples':rows,'max_step_seconds':1e-11,
            'native_storage_lengths':lengths,'rational_endpoints':endpoints,
            'snapshot_preserved':snapshot_preserved,'rise_detected':rise_detected,
            'fall_detected':fall_detected,'sample_history_empty':empty_history,
            'storage_capability':capability,
            'parent_peak_rss_bytes':int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024),'ngspice_shared_library':str(library),
            'ngspice_shared_library_sha256':hashlib.sha256(library.read_bytes()).hexdigest()}


if __name__=='__main__':
    Path(sys.argv[1]).write_text(json.dumps(run(),sort_keys=True,indent=2)+'\n')
