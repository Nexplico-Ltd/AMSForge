# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Test-only production compilation and independent analog phase oracles."""
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import pytest
from amsforge.project import load_project
from amsforge.elaboration import elaborate_project
from amsforge.ir.build_project import build_project_ir
from amsforge.backends.ngspice.lower import lower_ngspice
from amsforge.backends.ngspice.render import render_veriloga


def require_tools():
    if not shutil.which('openvaf') or not shutil.which('ngspice'):
        if os.environ.get('AMSFORGE_REQUIRE_NGSPICE_COSIM')=='1':
            pytest.fail('required native compiler/simulator unavailable')
        pytest.skip('native compiler/simulator unavailable')


def source(frequency=995e6, initial=.6, modulus=1.):
    return f'''module top(control,phase_out,clock_voltage);
      input control; output phase_out,clock_voltage;
      electrical control,phase_out,clock_voltage; real phase;
      analog begin
        phase=idtmod({frequency}+100000000.0*V(control),{initial},{modulus});
        V(phase_out)<+phase;
        V(clock_voltage)<+0.9+0.9*(phase<{modulus/2} ? 1.0 : -1.0);
      end endmodule'''


def compile_probe(tmp_path: Path, source_text: str):
    require_tools()
    (tmp_path/'source.vams').write_text(source_text)
    path=tmp_path/'project.json'
    path.write_text(json.dumps({'schema_version':'1.0','top':'top','sources':['source.vams']}))
    model=lower_ngspice(build_project_ir(elaborate_project(load_project(path))))
    va=tmp_path/'model.va';va.write_text(render_veriloga(model))
    binary=tmp_path/'model.osdi'
    run=subprocess.run(['openvaf',str(va),'-o',str(binary)],cwd=tmp_path,capture_output=True,text=True,timeout=120)
    assert run.returncode==0,run.stdout+run.stderr
    assert binary.stat().st_size>0
    return model,binary


def check_trace(path, *, initial, modulus, integral, horizon, expected_edges, edge_budget):
    previous=None; edges=[];count=0;max_phase_error=0.;first=None
    for line in path.open():
        time,phase,_,clock=map(float,line.split())
        assert all(math.isfinite(x) for x in (time,phase,clock))
        assert 0<=phase<modulus
        if first is None:first=(time,phase,clock)
        unwrapped=initial+integral(time)
        expected=unwrapped-modulus*math.floor(unwrapped/modulus)
        error=abs(phase-expected)
        max_phase_error=max(max_phase_error,min(error,abs(modulus-error)))
        level=clock>=.9
        if previous is not None and level!=previous:edges.append(time)
        previous=level;count+=1
    assert first[0]==0 and first[1]==pytest.approx(initial%modulus,abs=1e-12)
    assert time==pytest.approx(horizon,abs=1e-18)
    # One microcycle is below 1.01 fs at the benchmark frequency; it covers
    # accumulated native floating-point integration error over 4.096 us.
    assert max_phase_error<=1e-6,max_phase_error
    assert len(edges)==len(expected_edges),(len(edges),edges[:8])
    assert all(abs(a-b)<=edge_budget for a,b in zip(edges,expected_edges))
    return {'samples':count,'transitions':len(edges),'max_phase_error_cycles':max_phase_error,
            'max_edge_error_seconds':max((abs(a-b) for a,b in zip(edges,expected_edges)),default=0.)}
