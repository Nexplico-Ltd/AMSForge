# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Physical-only compiled pump/filter probe with an independent RC solution."""
from fractions import Fraction
import hashlib
import json
import math
import os
from pathlib import Path

from .cdr_vco_probe import compile_probe
from amsforge.backends.ngspice.cosim_adapter import NgspiceAnalogAdapter
from amsforge.backends.ngspice.cosim_config import NgspiceCosimConfig,NgspiceD2AChannel
from amsforge.backends.ngspice.solver_profile import NgspiceSolverPrecision
from amsforge.runtime.cosim_contracts import D2ABinding,D2AUpdate


def rc_value(voltage: float, charging_current: float, elapsed: Fraction, *,
             resistance: float=100000., capacitance: float=1e-12) -> float:
    exponent=-float(elapsed)/(resistance*capacitance)
    return voltage*math.exp(exponent)+resistance*charging_current*(-math.expm1(exponent))


def oracle_at(time: Fraction, changes: tuple[tuple[Fraction,float],...]) -> float:
    value=0.; previous=Fraction(0); current=0.
    for boundary,new_current in changes:
        if boundary>time: break
        value=rc_value(value,current,boundary-previous)
        previous=boundary;current=new_current
    return rc_value(value,current,time-previous)


def run_pulse_probe(output: Path, precision: NgspiceSolverPrecision) -> dict:
    output=Path(output);output.mkdir(parents=True,exist_ok=True)
    root=Path(__file__).resolve().parents[2]/'benchmarks/cdr/source'
    source='\n'.join((root/name).read_text() for name in ('charge_pump.vams','loop_filter.vams'))
    source+='''\nmodule top(up_voltage,dn_voltage,control);
      input up_voltage,dn_voltage; inout control;
      electrical up_voltage,dn_voltage,control;
      charge_pump pump(.up_voltage(up_voltage),.dn_voltage(dn_voltage),.control(control));
      loop_filter filter(.control(control));
    endmodule\n'''
    model,binary=compile_probe(output,source)
    library=Path(os.environ['AMSFORGE_NGSPICE_SHARED_LIBRARY'])
    deck=output/'pulse.cir'
    deck.write_text('Compiled pump and filter\n.model af_instance af_model\nN1 up dn ctl af_instance\nVup up 0 dc 0 external\nVdn dn 0 dc 0 external\n.tran 1p 2n\n.end\n')
    channels=(NgspiceD2AChannel('up','Vup','voltage'),NgspiceD2AChannel('dn','Vdn','voltage'))
    config=NgspiceCosimConfig((),channels,Fraction(1,10**12),120.,library,
        capacitor_state_nodes=('ctl',),model_input_nodes=('up','dn'),solver_precision=precision)
    samples=[]
    adapter=NgspiceAnalogAdapter(deck,config,model_path=binary,observation_sink=samples,observation_nodes=('ctl',))
    # Integer picosecond boundaries make pulse widths and overlaps exact.
    operations={100:{'up':1},200:{'up':0},400:{'dn':1},500:{'dn':0},
        700:{'up':1,'dn':1},800:{'up':0,'dn':0},1000:{'up':1},1050:{'dn':1},
        1100:{'up':0},1150:{'dn':0},1500:{'up':1},1600:{'up':0}}
    changes=[(Fraction(0),0.)];levels={'up':0,'dn':0}
    for ps,updates in sorted(operations.items()):
        levels.update(updates)
        current=2e-5 if levels=={'up':1,'dn':0} else -2e-5 if levels=={'up':0,'dn':1} else 0.
        changes.append((Fraction(ps,10**12),current))
    changes=tuple(changes);current=Fraction(0)
    bindings=tuple(D2ABinding(name,name,name,((0,0.),(1,1.8))) for name in ('up','dn'))
    try:
        adapter.initialize((),bindings)
        for ps in sorted(set(range(10,2001,10))|set(operations)):
            target=Fraction(ps,10**12)
            while current<target:
                arrival=adapter.advance(target)
                assert arrival.time>current,'pulse probe failed to advance'
                current=arrival.time
            if ps in operations:
                adapter.apply_updates(current,tuple(D2AUpdate(name,name,1.8*value) for name,value in operations[ps].items()))
                adapter.reevaluate(current)
    finally:
        adapter.close()
        (output/'observations.json').write_text(json.dumps(samples,indent=2)+'\n')
        if adapter.runtime_deck_bytes is not None:(output/'ngspice-runtime.cir').write_bytes(adapter.runtime_deck_bytes)
        if adapter.solver_readback_bytes is not None:(output/'ngspice-solver-options.txt').write_bytes(adapter.solver_readback_bytes)
    errors=[]
    for row in samples:
        time=Fraction(**row['time']);actual=row['voltages']['v(ctl)'];expected=oracle_at(time,changes)
        errors.append(dict(time=row['time'],actual_volts=actual,analytic_volts=expected,error_volts=abs(actual-expected)))
    result=dict(max_absolute_error_volts=max(r['error_volts'] for r in errors),samples=len(errors),
        observed_options=adapter.solver_observed_options,cases=['up','dn','both','overlap','release','repeated_pause'],
        initial_control_volts=errors[0]['actual_volts'],library_sha256=hashlib.sha256(library.read_bytes()).hexdigest(),
        source_sha256=hashlib.sha256(source.encode()).hexdigest(),model_sha256=hashlib.sha256(binary.read_bytes()).hexdigest())
    (output/'analytic-errors.json').write_text(json.dumps(errors,indent=2)+'\n')
    (output/'pulse-summary.json').write_text(json.dumps(result,indent=2)+'\n')
    return result
