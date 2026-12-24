# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Repeated shared-library stops retain production-generated analog phase."""
from fractions import Fraction
import json
import math
import os
from pathlib import Path
import pytest
from .cdr_vco_probe import compile_probe,source
from amsforge.backends.ngspice.cosim_adapter import NgspiceAnalogAdapter
from amsforge.backends.ngspice.cosim_config import NgspiceA2DConfig,NgspiceD2AChannel,NgspiceCosimConfig
from amsforge.runtime.cosim_contracts import A2DBinding,D2ABinding,D2AUpdate


@pytest.mark.parametrize('feedback',[False,True])
def test_generated_vco_shared_pause_and_feedback(tmp_path,feedback):
    model,binary=compile_probe(tmp_path,source())
    library=os.environ.get('AMSFORGE_NGSPICE_SHARED_LIBRARY')
    if not library:
        if os.environ.get('AMSFORGE_REQUIRE_NGSPICE_COSIM')=='1':pytest.fail('required shared library unavailable')
        pytest.skip('shared library unavailable')
    deck=tmp_path/'shared.cir'
    deck.write_text('Generated shared VCO\n.model af_instance af_model\nVcontrol ctl 0 dc 0 external\nN1 ctl phase clk af_instance\n.tran 1p 2n\n.end\n')
    config=NgspiceCosimConfig((NgspiceA2DConfig('clock','clk',.9,observation='model_output'),),
        (NgspiceD2AChannel('control','Vcontrol','voltage'),),Fraction(1,10**12),120.,
        library_path=Path(library),model_output_nodes=('clk',),model_input_nodes=('ctl',))
    observations=[]
    adapter=NgspiceAnalogAdapter(deck,config,model_path=binary,observation_sink=observations,
                                observation_nodes=('phase','clk'))
    edges=[]; change=Fraction(12,10**10);current=Fraction(0)
    try:
        initial=adapter.initialize((A2DBinding('clock','clock','clock'),),
                                   (D2ABinding('control','control','control',((0,0.),(1,.1))),))
        assert all(n.value==0 for n in initial.notifications)
        targets=sorted({Fraction(39,10**11),Fraction(42,10**11),Fraction(99,10**11),
                        Fraction(102,10**11),change,Fraction(2,10**9),
                        *[Fraction.from_float(x/995e6) for x in (.4,.9,1.4,1.9)]})
        for target in targets:
            while current<target:
                arrival=adapter.advance(target)
                assert arrival.time>current or arrival.notifications
                current=arrival.time
                edges.extend((float(current),n.value) for n in arrival.notifications)
            if feedback and target==change:
                adapter.apply_updates(current,(D2AUpdate('control','control',.1),))
                assert not adapter.reevaluate(current).notifications
    finally:
        adapter.close()
        (tmp_path/'observations.json').write_text(json.dumps(observations,indent=2))
        (tmp_path/'edges.json').write_text(json.dumps(edges,indent=2))
    expected=[]
    for cycles in (.4,.9,1.4,1.9):
        before=995e6*float(change)
        expected.append(cycles/995e6 if not feedback or cycles<=before else float(change)+(cycles-before)/1005e6)
    assert [level for _,level in edges]==[1,0,1,0]
    assert all(abs(t-e)<=1e-12+1e-18 for (t,_),e in zip(edges,expected)),(edges,expected)
    max_error=0.
    for row in observations:
        t=row['time']['numerator']/row['time']['denominator']
        phase=row['voltages']['v(phase)'];assert math.isfinite(phase) and 0<=phase<1.
        u=.6+995e6*t+(1e7*max(0.,t-float(change)) if feedback else 0.)
        error=abs(phase-(u-math.floor(u)))
        max_error=max(max_error,min(error,abs(1-error)))
    # A 10 MHz discontinuity may be integrated over at most one 1 ps step.
    budget=1e-6+(1e7*1e-12 if feedback else 0.)
    assert max_error<=budget,max_error
    assert current==Fraction(2,10**9)
