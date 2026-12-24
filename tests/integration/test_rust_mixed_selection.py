# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace
import json
import pytest
from amsforge.cli import main
from amsforge.runtime.event_engine import resolve_event_engine
from tests.integration.test_project_cli import mixed_fixture

def test_mixed_domain_defaults_and_overrides():
    assert resolve_event_engine(None,mixed=True)=='python'
    assert resolve_event_engine('python',mixed=True)=='python'
    assert resolve_event_engine('rust',mixed=True)=='rust'
    assert resolve_event_engine(None,mixed=False)=='rust'

@pytest.mark.parametrize('engine',['python','rust'])
def test_project_cli_runs_selected_physical_engine(tmp_path,monkeypatch,engine):
    if engine=='rust':pytest.importorskip('amsforge_rust_runtime')
    import amsforge.project_commands as commands
    from amsforge.runtime.cosim_contracts import AnalogArrival
    from amsforge.runtime.sampled_voltage import SampledRealValue
    from tests.backend.test_ngspice_storage import storage_metadata
    project,config,deck=mixed_fixture(tmp_path)
    library=tmp_path/'lib.so';library.write_bytes(b'library fixture')
    Path(str(library)+'.storage.json').write_text(json.dumps(storage_metadata(library)))
    def compile_model(command,*,cwd,timeout):
        (cwd/'model.osdi').write_bytes(b'compiled fixture');return SimpleNamespace(returncode=0,stdout='',stderr='')
    class Adapter:
        discontinuity_capability=None
        def __init__(self,*args,**kwargs):pass
        def configure_samples(self,bindings):self.bindings=bindings
        def initialize(self,a2d,d2a):return AnalogArrival(Fraction(0),())
        def advance(self,limit):return AnalogArrival(limit,())
        def sample_at(self,time):return tuple(SampledRealValue(b.id,0.9) for b in self.bindings)
        def reevaluate(self,time):return AnalogArrival(time,())
        def apply_updates(self,time,updates):pass
        def close(self):pass
    monkeypatch.setattr(commands,'_compile_openvaf',compile_model)
    monkeypatch.setattr(commands,'_library_path',lambda:library)
    monkeypatch.setattr(commands,'NgspiceAnalogAdapter',Adapter)
    monkeypatch.setattr(commands,'run_project_simulation',lambda *a,**kw:commands._run_project_simulation_in_process(*a,**{k:v for k,v in kw.items() if k in {'until_tick','config_bytes','deck_bytes','policy_bytes','solver_profile_bytes','event_engine'}}))
    out=tmp_path/'result'
    assert main(['simulate','--event-engine',engine,'--project',str(project),'--bridges',str(config),'--testbench',str(deck),'--until-tick','1000','--output-dir',str(out)])==0
    manifest=json.loads((out/'manifest.json').read_bytes())
    assert ('event_engine' in manifest)==(engine=='rust')
    if engine=='rust':assert manifest['event_engine']['protocol_version']==4
    rows=[json.loads(line) for line in (out/'assignments.ndjson').read_bytes().splitlines()]
    assert any(row['value']==0.9 and row['statement_id']!='sampled-real' for row in rows)


def test_missing_mixed_runtime_fails_before_tools_or_publication(tmp_path,monkeypatch):
    import importlib.metadata
    from amsforge.project import load_project
    from amsforge.bridges.config import parse_bridge_config
    from amsforge.project_commands import _run_project_simulation_in_process
    from amsforge.runtime.rust_core.loader import RustEngineError
    project,config,deck=mixed_fixture(tmp_path)
    original=importlib.metadata.version
    def version(name):
        if name=='amsforge-rust-runtime':raise importlib.metadata.PackageNotFoundError(name)
        return original(name)
    monkeypatch.setattr(importlib.metadata,'version',version)
    out=tmp_path/'missing'
    with pytest.raises(RustEngineError,match='install matching'):
        _run_project_simulation_in_process(load_project(project),parse_bridge_config(config.read_text(),str(config)),out,
            until_tick=1000,config_bytes=config.read_bytes(),deck_bytes=deck.read_bytes(),event_engine='rust')
    assert not out.exists() and not list(tmp_path.glob('.missing.amsforge-*'))
