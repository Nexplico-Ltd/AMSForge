# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Compiled discontinuity probe with independent RC and phase witnesses."""
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys

from amsforge.backends.ngspice import cosim_adapter as adapter_module
from amsforge.backends.ngspice.cosim_adapter import NgspiceAnalogAdapter
from amsforge.backends.ngspice.cosim_config import NgspiceCosimConfig, NgspiceD2AChannel, NgspiceA2DConfig
from amsforge.backends.ngspice.solver_profile import NgspiceSolverPrecision
from amsforge.runtime.cosim_contracts import A2DBinding, D2ABinding, D2AUpdate
from tests.backend.cdr_solver_probe import rc_value
from tests.backend.cdr_vco_probe import compile_probe


def time_record(t):
    return dict(numerator=t.numerator, denominator=t.denominator)


def run_case(output, library, precision, mode, bias, forced_time, legacy, *, model_path=None):
    output.mkdir()
    if legacy:
        # Explicit negative characterization, confined to this test subprocess.
        adapter_module.verify_discontinuity_capability = lambda path: {'legacy_characterization': True}
        adapter_module.verify_crossing_capability = lambda path: {'legacy_characterization': True}
        class LegacyAdapter(NgspiceAnalogAdapter):
            def _arm_crossings(self):
                pass

            def _make_library(self):
                native = super()._make_library()
                native.notify_external_discontinuity = lambda: None
                return native
        adapter_class = LegacyAdapter
    else:
        adapter_class = NgspiceAnalogAdapter
    deck = output/'probe.cir'
    deck.write_text('Compiled discontinuity probe\n.model af_instance af_model\n'
        'N1 up dn ctl phase clock af_instance\nVup up 0 dc 0 external\n'
        f'Vdn dn 0 dc 0 external\nIbias 0 ctl {bias:.17g}\n.tran 1p 2n\n.end\n')
    crossing = (NgspiceA2DConfig('clock', 'clock', .9, observation='model_output'),) if mode == 'a2d' else ()
    config = NgspiceCosimConfig(crossing,
        tuple(NgspiceD2AChannel(n, 'V'+n, 'voltage') for n in ('up','dn')),
        Fraction(1,10**12), 120., library, capacitor_state_nodes=('ctl',),
        model_input_nodes=('up','dn'), model_output_nodes=('phase','clock'), solver_precision=precision)
    samples = []
    adapter = adapter_class(deck, config, model_path=model_path or output.parent/'compiled/model.osdi',
        observation_sink=samples, observation_nodes=('ctl','phase','clock'))
    bindings = tuple(D2ABinding(n,n,n,((0,0.),(1,1.8))) for n in ('up','dn'))
    initial = bias*100000.
    operations = {0:{'dn':1},100:{'dn':0},150:{'up':1},200:{'dn':1},
                  250:{'up':0},300:{'dn':0},350:{'up':1},400:{'up':0}}
    levels = dict(up=0,dn=0)
    changes = [(Fraction(0),bias)]
    states = []
    try:
        adapter.initialize((A2DBinding('clock','clock','clock'),) if crossing else (), bindings)
        arrival = adapter.advance(Fraction(15,10**10) if crossing else forced_time)
        boundary = arrival.time
        assert arrival.notifications if crossing else boundary == forced_time
        for ps, updates in operations.items():
            when = boundary+Fraction(ps,10**12)
            if ps:
                arrival = adapter.advance(when)
                assert arrival.time == when and not arrival.notifications
            before = dict(adapter._accepted_values)
            adapter.apply_updates(when, tuple(D2AUpdate(n,n,1.8*v) for n,v in updates.items()))
            evaluated = adapter.reevaluate(when)
            assert evaluated.time == when and not evaluated.notifications
            states.append(dict(time=time_record(when), before=before, after=dict(adapter._accepted_values)))
            levels.update(updates)
            pump = 2e-5 if levels == dict(up=1,dn=0) else -2e-5 if levels == dict(up=0,dn=1) else 0.
            changes.append((when,bias+pump))
        end = boundary+Fraction(450,10**12)
        assert adapter.advance(end).time == end
    finally:
        adapter.close()
        (output/'observations.json').write_text(json.dumps(samples,indent=2)+'\n')
        (output/'ngspice-messages.txt').write_text('\n'.join(adapter.messages)+'\n')
        if adapter.runtime_deck_bytes is not None:
            (output/'ngspice-runtime.cir').write_bytes(adapter.runtime_deck_bytes)
        if adapter.solver_readback_bytes is not None:
            (output/'ngspice-solver-options.txt').write_bytes(adapter.solver_readback_bytes)
    errors = []
    phase_errors = []
    for row in samples:
        time = Fraction(**row['time'])
        value = initial
        previous = Fraction(0)
        current = bias
        for at, updated in changes:
            if at > time: break
            value = rc_value(value,current,at-previous)
            previous,current = at,updated
        expected = rc_value(value,current,time-previous)
        actual = row['voltages']['v(ctl)']
        errors.append(dict(time=row['time'],actual=actual,expected=expected,error=actual-expected))
        delta = abs(row['voltages']['v(phase)']-(.6+995e6*float(time))%1.)
        phase_errors.append(min(delta,abs(1.-delta)))
    first = next(r for r in errors if Fraction(**r['time']) > boundary)
    h = float(Fraction(**first['time'])-boundary)
    first['step_seconds'] = h
    first['first_order'] = (initial*1e-12+h*(bias-2e-5))/(1e-12+h/1e5)
    summary = dict(mode=mode,bias_amperes=bias,boundary=time_record(boundary),first_post_update=first,
        max_rc_error_volts=max(abs(r['error']) for r in errors),max_phase_error_cycles=max(phase_errors),
        cached_state_unchanged=all(r['before']==r['after'] for r in states),
        observed_options=adapter.solver_observed_options,samples=len(samples),legacy_characterization=legacy)
    (output/'state-checks.json').write_text(json.dumps(states,indent=2)+'\n')
    (output/'analytic-errors.json').write_text(json.dumps(errors,indent=2)+'\n')
    (output/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')


def compile_discontinuity_probe(build: Path) -> None:
    build.mkdir()
    root = Path(__file__).parents[2]/'benchmarks/cdr/source'
    source = '\n'.join((root/n).read_text() for n in ('charge_pump.vams','loop_filter.vams'))
    source += '''
module top(up_voltage,dn_voltage,control,phase_out,clock_voltage);
 input up_voltage,dn_voltage; inout control; output phase_out,clock_voltage;
 electrical up_voltage,dn_voltage,control,phase_out,clock_voltage; real phase;
 charge_pump pump(.up_voltage(up_voltage),.dn_voltage(dn_voltage),.control(control));
 loop_filter filter(.control(control));
 analog begin
  phase=idtmod(995e6,0.6,1.0);
  V(phase_out)<+phase;
  V(clock_voltage)<+0.9+0.9*(phase<0.5 ? 1.0 : -1.0);
 end
endmodule
'''
    compile_probe(build,source)


def run_discontinuity_probe(output: Path, *, library_path: Path,
                            precision: NgspiceSolverPrecision, legacy=False) -> dict:
    output = Path(output)
    compile_discontinuity_probe(output/'compiled')
    options = output/'precision.json'
    options.write_text(json.dumps(precision.options()))
    cases = []
    for bias in ((0.,) if legacy else (0.,1e-7)):
        boundary = None
        for mode in (('a2d',) if legacy else ('a2d','forced')):
            case = output/f'{bias}-{mode}'
            args = [sys.executable,'-m','tests.backend.ngspice_discontinuity_probe',str(case),
                str(library_path),str(options),mode,str(bias),str(boundary or 0),str(int(legacy))]
            result = subprocess.run(args,capture_output=True,text=True,timeout=120)
            (output/(case.name+'.stdout')).write_text(result.stdout)
            (output/(case.name+'.stderr')).write_text(result.stderr)
            assert result.returncode == 0, result.stdout+result.stderr
            summary = json.loads((case/'summary.json').read_text())
            cases.append(summary)
            if mode == 'a2d': boundary = Fraction(**summary['boundary'])
            else: assert Fraction(**summary['boundary']) == boundary
    result = dict(cases=cases,library_sha256=hashlib.sha256(library_path.resolve().read_bytes()).hexdigest())
    (output/'summary.json').write_text(json.dumps(result,indent=2)+'\n')
    return result


if __name__ == '__main__':
    out,library,options,mode,bias,boundary,legacy = sys.argv[1:]
    p = NgspiceSolverPrecision(**json.loads(Path(options).read_text()))
    run_case(Path(out),Path(library),p,mode,float(bias),Fraction(boundary),bool(int(legacy)))
