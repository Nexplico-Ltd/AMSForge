# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Physical qualification of production-generated CDR phase, not raw idtmod."""
import json
import subprocess
import pytest
from .cdr_vco_probe import compile_probe,source,check_trace


def run_probe(tmp_path, *, frequency=995e6,initial=.6,modulus=1.,horizon=2e-9,control='0',integral=None,edges=None):
    model,binary=compile_probe(tmp_path,source(frequency,initial,modulus))
    deck=tmp_path/'test.cir'
    deck.write_text(f'Generated analog phase\n.model af_instance af_model\nVcontrol ctl 0 {control}\nN1 ctl phase clk af_instance\n.control\npre_osdi {binary}\nset numdgt=17\ntran 2p {horizon}\nwrdata trace.dat v(phase) v(clk)\n.endc\n.end\n')
    run=subprocess.run(['ngspice','-b',str(deck)],cwd=tmp_path,capture_output=True,text=True,timeout=1800)
    (tmp_path/'native.log').write_text(run.stdout+run.stderr)
    assert run.returncode==0,run.stdout+run.stderr
    report=check_trace(tmp_path/'trace.dat',initial=initial,modulus=modulus,
        integral=integral or (lambda t:frequency*t),horizon=horizon,expected_edges=edges,edge_budget=4e-12)
    (tmp_path/'summary.json').write_text(json.dumps(report,indent=2)+'\n')
    return report


def test_generated_vco_initial_phase_and_four_edges(tmp_path):
    report=run_probe(tmp_path,edges=[x/995e6 for x in (.4,.9,1.4,1.9)])
    assert report['transitions']==4


@pytest.mark.parametrize('frequency,initial,modulus,horizon,cycles',[
    (995e6,2.6,1.,2e-9,[.4,.9,1.4,1.9]),
    (-995e6,-.4,1.,2e-9,[-.1,-.6,-1.1,-1.6]),
    (995e6,1.2,2.,4e-9,[.8,1.8,2.8,3.8]),
    (0.,.3,1.,2e-9,[]),
])
def test_generated_vco_frequency_and_modulus_cases(tmp_path,frequency,initial,modulus,horizon,cycles):
    run_probe(tmp_path,frequency=frequency,initial=initial,modulus=modulus,horizon=horizon,
              edges=[x/frequency for x in cycles])


def test_generated_vco_ramped_frequency(tmp_path):
    def integral(t):
        ramp=max(0.,min(t,1e-9)-.5e-9)
        return 995e6*t+1e16*ramp*ramp+1e7*max(0.,t-1e-9)
    edges=[]
    for target in (.4,.9,1.4,1.9):
        lo,hi=0.,2e-9
        for _ in range(64):
            mid=(lo+hi)/2
            if integral(mid)<target:lo=mid
            else:hi=mid
        edges.append((lo+hi)/2)
    run_probe(tmp_path,control='PWL(0 0 0.5n 0 1n 0.1 2n 0.1)',integral=integral,edges=edges)


def test_generated_vco_full_horizon(tmp_path):
    report=run_probe(tmp_path,horizon=4.096e-6,edges=[(.4+.5*i)/995e6 for i in range(8151)])
    assert report['transitions']==8151
