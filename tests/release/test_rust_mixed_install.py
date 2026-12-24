# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Installed mixed API, plus the physical project CLI when native tools are selected."""
import importlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import venv
import pytest
from tests.release.test_package_smoke import _install_checkout_copy

PROGRAM = "import json,sys,importlib.util\nfrom fractions import Fraction as F\nfrom pathlib import Path\nfrom amsforge.frontend.analyzer import analyze_text\nfrom amsforge.ir import build_event_ir\nfrom amsforge.runtime.cosim import CosimCoordinator\nfrom amsforge.runtime.physical_time import CosimConfig\nfrom amsforge.runtime.cosim_contracts import A2DBinding,D2ABinding,A2DNotification,AnalogArrival\nfrom amsforge.runtime.event_engine import resolve_event_engine\nengine,output=sys.argv[1:3]\nif len(sys.argv)>3:assert importlib.util.find_spec('amsforge_rust_runtime') is None\nassert resolve_event_engine(None,mixed=True)=='python'\nmodule=build_event_ir(analyze_text('module m; integer clk,out,q; initial begin out=0; #1 out=1; end always @(posedge clk) q=1; endmodule','installed.vams'))\nclass Analog:\n def __init__(self):self.sent=False;self.updates=[]\n def initialize(self,a2d,d2a):return AnalogArrival(F(0),(A2DNotification('sense',0),))\n def advance(self,limit):\n  if not self.sent and limit>=F(1,3):self.sent=True;return AnalogArrival(F(1,3),(A2DNotification('sense',1),))\n  return AnalogArrival(limit,())\n def apply_updates(self,time,updates):self.updates.extend((time,u.value) for u in updates)\n def reevaluate(self,time):return AnalogArrival(time,())\n def close(self):pass\nanalog=Analog()\nc=CosimCoordinator(module,analog,CosimConfig(F(1,3),F(2,3)),event_engine=engine,a2d=(A2DBinding('sense','clk','v'),),d2a=(D2ABinding('drive','out','drive',((0,0.0),(1,1.8))),))\nresult=c.run()\nassert dict(result.state)=={'clk':1,'out':1,'q':1}\nassert analog.updates==[(F(0),0.0),(F(1,3),1.8)]\nroot=Path(output);root.mkdir()\n(root/'events.ndjson').write_bytes(result.events_ndjson)\n(root/'assignments.ndjson').write_bytes(result.assignments_ndjson)\n(root/'state.json').write_text(json.dumps(dict(result.state),sort_keys=True))\nif engine=='rust':\n from amsforge.runtime.rust_core.provenance import runtime_identity\n assert runtime_identity()['protocol_version']==4\n"

def runtime_wheel():
    value=os.environ.get('AMSFORGE_RUST_RUNTIME_WHEEL')
    if value is None:
        if os.environ.get('AMSFORGE_REQUIRE_RUST_PACKAGES')=='1':pytest.fail('required optional wheel missing')
        pytest.skip('matching optional runtime wheel is not configured')
    return Path(value).resolve()

def pure_environment(root,wheel):
    venv.EnvBuilder(with_pip=True,system_site_packages=False).create(root)
    python=root/'bin/python'
    environment=dict(os.environ);environment.pop('PYTHONPATH',None)
    subprocess.run([str(python),'-m','pip','install','--no-index','--no-deps','--force-reinstall',str(wheel)],env=environment,check=True,capture_output=True,text=True)
    target=Path(subprocess.check_output([str(python),'-c','import site; print(site.getsitepackages()[0])'],text=True).strip())
    # Copy only the already installed locked runtime dependencies, never the optional runtime.
    for name in ('lark','yaml'):
        source=Path(importlib.import_module(name).__file__).parent
        shutil.copytree(source,target/name)
    return python

def test_installed_physical_api_matches_pure_python(tmp_path):
    native_wheel=runtime_wheel()
    _,base_wheel,_=_install_checkout_copy(tmp_path/'build')
    python=pure_environment(tmp_path/'installed',base_wheel)
    subprocess.run([str(python),'-m','pip','install','--no-index','--no-deps','--force-reinstall',str(native_wheel)],check=True,capture_output=True,text=True)
    outside=tmp_path/'outside';outside.mkdir();script=outside/'simulate.py';script.write_text(PROGRAM)
    environment=dict(os.environ);environment.pop('PYTHONPATH',None)
    for engine in ('rust','python'):
        result=subprocess.run([str(python),str(script),engine,str(outside/engine)],cwd=outside,env=environment,capture_output=True,text=True)
        assert result.returncode==0,result.stdout+result.stderr
    pure=pure_environment(tmp_path/'pure',base_wheel)
    result=subprocess.run([str(pure),str(script),'python',str(outside/'offline'),'without-native'],cwd=outside,env=environment,capture_output=True,text=True)
    assert result.returncode==0,result.stdout+result.stderr
    for name in ('events.ndjson','assignments.ndjson','state.json'):
        assert (outside/'rust'/name).read_bytes()==(outside/'python'/name).read_bytes()==(outside/'offline'/name).read_bytes()

def test_installed_project_cross_cli_and_extension_free_verification(tmp_path):
    from tests.backend.cdr_vco_probe import require_tools
    require_tools()
    native_wheel=runtime_wheel()
    _,base_wheel,_=_install_checkout_copy(tmp_path/'build')
    python=pure_environment(tmp_path/'installed',base_wheel)
    subprocess.run([str(python),'-m','pip','install','--no-index','--no-deps','--force-reinstall',str(native_wheel)],check=True,capture_output=True,text=True)
    outside=tmp_path/'outside';outside.mkdir()
    from tests.cross_helpers import cross_project
    project,config,deck=cross_project(outside)
    environment=dict(os.environ);environment.pop('PYTHONPATH',None)
    for engine,options in (('rust',['--event-engine','rust']),('hybrid',['--cosim-backend','rust-hybrid']),('python',['--event-engine','python']),('default',[])):
        result=subprocess.run([str(python.parent/'amsforge'),'simulate','--project',str(project),'--bridges',str(config),'--testbench',str(deck),'--until-tick','4000','--output-dir',str(outside/engine),*options],cwd=outside,env=environment,capture_output=True,text=True,timeout=180)
        assert result.returncode==0,result.stdout+result.stderr
        manifest=json.loads((outside/engine/'manifest.json').read_bytes())
        assert ('event_engine' in manifest)==(engine!='python')
        if engine=='hybrid':
            assert manifest['event_engine']['protocol_version']==4
        elif engine in ('rust','default'):
            assert manifest['event_engine']['implementation']=='native-worker'
            assert manifest['cosim_backend']['kind']=='rust-native'
        model=json.loads((outside/engine/'model.ir.json').read_bytes())
        owned=model['cross_states'][0]['symbol']
        state=json.loads((outside/engine/'state.json').read_bytes())
        assert next(d['value'] for d in state['declarations'] if d['name']==owned)==4
    for name in ('events.ndjson','assignments.ndjson','state.json','synchronization.ndjson'):
        assert (outside/'rust'/name).read_bytes()==(outside/'python'/name).read_bytes()==(outside/'default'/name).read_bytes()==(outside/'hybrid'/name).read_bytes()
    pure=pure_environment(tmp_path/'pure',base_wheel)
    (outside/'source.vams').unlink();project.unlink()
    result=subprocess.run([str(pure.parent/'amsforge'),'verify',str(outside/'rust'),'--source-cross','--output-dir',str(outside/'verification')],cwd=outside,env=environment,capture_output=True,text=True,timeout=120)
    assert result.returncode==0,result.stdout+result.stderr
