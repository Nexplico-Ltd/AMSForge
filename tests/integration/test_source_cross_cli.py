# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Project source-cross routing and deterministic inspectable artifacts."""
import json
from fractions import Fraction
import hashlib
from pathlib import Path
from types import SimpleNamespace
import pytest
from amsforge.cli import main
from amsforge.project import load_project
from amsforge.bridges.config import parse_bridge_config
from amsforge.project_commands import _run_project_simulation_in_process, compile_project
from amsforge.runtime.cosim_contracts import AnalogArrival
from amsforge.runtime.cross_events import CrossNotification
from tests.cross_helpers import cross_project,SOURCE


def test_project_cross_compile_separates_source_bodies_from_osdi(tmp_path):
    project,cfg,deck=cross_project(tmp_path)
    out=tmp_path/'compiled'
    assert main(['compile','--project',str(project),'--bridges',str(cfg),'--backend','ngspice','--output-dir',str(out)])==0
    ir=json.loads((out/'model.ir.json').read_text())
    assert ir['schema_version']=='1.12' and ir['cross_states'][0]['initial_value']==0
    va=(out/'model.va').read_text()
    assert 'cross(' not in va and 'count' not in va
    assert ir['cross_events'][0]['source_aliases']==['top.clk']


def scripted_run(tmp_path,monkeypatch,*,missing_capability=False,feedback=False,logical_source='./source.vams',event_engine='python',recording=False):
    from amsforge.backends.ngspice.source_cross import _SOURCE_IDENTITY,_QUALIFICATION_SHA256
    import amsforge.project_commands as commands
    project,cfg,deck=cross_project(tmp_path,source=SOURCE.replace('count=count+1','count=1'))
    project_data=json.loads(project.read_text());project_data['sources']=[logical_source];project.write_text(json.dumps(project_data))
    if feedback:
        data=json.loads(cfg.read_text())
        data['bridges']['d2a']=[dict(id='drive',source='top.count',channel='drive',quantity='voltage',value_map=[[0,0.0],[1,0.01]],update='ideal')]
        data['backends']['ngspice']['d2a']=[dict(channel='drive',source_name='Vcontrol',source_kind='voltage')]
        cfg.write_text(json.dumps(data))
        deck.write_text(deck.read_text().replace('N1 clk','Vcontrol ctl 0 dc 0 external\nN1 clk'))
    input=load_project(project);config=parse_bridge_config(cfg.read_text(),str(cfg))
    module=compile_project(input,config)
    digest='a'*64
    capability={**_SOURCE_IDENTITY,'library_sha256':digest,'manifest_sha256':'b'*64,
                'physical_probes':dict(smooth='c'*64,zero_plateau='d'*64,capacity='e'*64,qualification_sha256=_QUALIFICATION_SHA256)}
    capability_bytes=(json.dumps({k:v for k,v in capability.items() if k!='manifest_sha256'},sort_keys=True,indent=2)+'\n').encode()
    capability['manifest_sha256']=hashlib.sha256(capability_bytes).hexdigest()
    def compiler(args,*,cwd,timeout):
        (cwd/'model.osdi').write_bytes(b'compiled fixture');return SimpleNamespace(returncode=0,stdout='',stderr='')
    monkeypatch.setattr(commands,'_compile_openvaf',compiler)
    monkeypatch.setattr(commands,'_library_path',lambda:tmp_path/'lib.so')
    monkeypatch.setattr(commands,'verify_storage_capability',lambda path:{'library_sha256':digest,'capability':'circuit-scoped-save-none-v2'})
    class Adapter:
        discontinuity_capability=None
        crossing_refinement_evidence=None
        source_cross_capability=None if missing_capability else capability
        source_cross_manifest_bytes=capability_bytes
        @property
        def runtime_deck_bytes(self):
            from amsforge.backends.ngspice.runtime_deck import prepare_runtime_deck
            return prepare_runtime_deck(deck.read_bytes(),max_step_seconds=config.max_step_seconds,save_none=True,precision=None,source_cross=True)
        def __init__(self,deck,backend,**options):
            self.backend=backend;self.options=options;self.i=0;self.bindings=None
        def configure_cross_events(self,bindings):self.bindings=bindings
        def configure_samples(self,bindings):assert not bindings
        @property
        def source_cross_baseline(self):return [dict(monitor_id=c.monitor_id,node=c.node,voltage=.8,side=-1) for c in self.backend.cross]
        def initialize(self,a2d,d2a):
            assert not a2d and len(self.backend.cross)==1 and self.bindings
            self.options['observation_sink'].append({'time':dict(numerator=0,denominator=1),'voltages':{'v(clk)':.8}})
            return AnalogArrival(Fraction(0),())
        def advance(self,limit):
            self.i+=1
            if self.i<=3:
                time=Fraction(self.i,10**9);c=self.backend.cross[0]
                n=CrossNotification(c.monitor_id,1,self.i*2-1)
                # A complete physical history includes the filtered falling reset.
                if self.i>1:self.options['observation_sink'].append({'time':dict(numerator=2*self.i-1,denominator=2*10**9),'voltages':{'v(clk)':.8}})
                self.options['observation_sink'].append({'time':dict(numerator=time.numerator,denominator=time.denominator),'voltages':{'v(clk)':1.}})
                self.options['cross_sink'].append(dict(time=dict(numerator=time.numerator,denominator=time.denominator),monitor_id=c.monitor_id,direction=1,observation_id=n.observation_id))
                return AnalogArrival(time,(),(n,))
            self.options['observation_sink'].append({'time':dict(numerator=limit.numerator,denominator=limit.denominator),'voltages':{'v(clk)':1.}})
            return AnalogArrival(limit,())
        def apply_updates(self,time,updates):assert feedback or not updates
        def reevaluate(self,time):return AnalogArrival(time,())
        def close(self):pass
    recording_options={}
    if recording:
        from amsforge.elaboration import elaborate_project
        from amsforge.probes import ProbeContext,ProbeConfig,ProbeRequest,validate_probes,standard_operations,build_probe_environment,render_probe_artifact
        context=ProbeContext(elaborate_project(input),module,config)
        environment=build_probe_environment(context,deck_bytes=deck.read_bytes())
        result=validate_probes(context,ProbeConfig((ProbeRequest('top.count','event_value'),)),registry=standard_operations(),environment=environment)
        assert result.status=='valid'
        recording_options=dict(probe_plan_bytes=render_probe_artifact(result.probe_plan).encode(),recording_policy_bytes=b'{"schema_version":"1.0","accepted_analog_samples":false}')
    out=tmp_path/'run'
    _run_project_simulation_in_process(input,config,out,until_tick=4000,config_bytes=cfg.read_bytes(),deck_bytes=deck.read_bytes(),adapter_factory=Adapter,event_engine=event_engine,**recording_options)
    return out,input,config,module


def test_cross_only_simulation_preserves_repeated_constant_assignments(tmp_path,monkeypatch):
    out,input,config,module=scripted_run(tmp_path,monkeypatch)
    writes=[json.loads(line) for line in (out/'assignments.ndjson').read_text().splitlines()]
    owned=module.cross_states[0].symbol
    assert [r['value'] for r in writes if r['target']==owned]==[1,1,1]
    manifest=json.loads((out/'manifest.json').read_text())
    assert manifest['source_cross_events']['inventory'][0]['source_origin']==module.cross_events[0].origin_id
    assert (out/'inputs/sources/source.vams').read_bytes()==input.sources[0].content
    assert manifest['source_cross_events']['baseline']['sha256']==hashlib.sha256((out/'source-cross-baseline.json').read_bytes()).hexdigest()


def test_legacy_source_route_refuses_cross_execution(tmp_path):
    project,cfg,deck=cross_project(tmp_path)
    out=tmp_path/'legacy'
    assert main(['simulate',str(tmp_path/'source.vams'),'--testbench',str(deck),'--output-dir',str(out)])!=0
    assert not out.exists()


def test_source_cross_publication_preserves_concurrent_destination(tmp_path,monkeypatch):
    import amsforge.project_commands as commands
    original=commands._publish_new_directory
    def race(stage,target):
        target.mkdir();(target/'sentinel').write_text('keep');original(stage,target)
    monkeypatch.setattr(commands,'_publish_new_directory',race)
    with pytest.raises(OSError):scripted_run(tmp_path,monkeypatch)
    assert (tmp_path/'run/sentinel').read_text()=='keep'
    assert not list(tmp_path.glob('.run.amsforge-*'))


def test_source_cross_compile_refuses_wrong_concrete_output_before_tool_load(tmp_path,monkeypatch):
    from amsforge.backends.ngspice.source_cross import resolve_bound_source_cross
    project,cfg,deck=cross_project(tmp_path)
    cfgdata=json.loads(cfg.read_text());cfgdata['backends']['ngspice']['cross'][0]['node']='other'
    config=parse_bridge_config(json.dumps(cfgdata),str(cfg));module=compile_project(load_project(project),config)
    with pytest.raises(ValueError):resolve_bound_source_cross(module,config,deck.read_bytes())


def test_missing_source_capability_publishes_no_success(tmp_path,monkeypatch):
    with pytest.raises((ValueError,RuntimeError)):scripted_run(tmp_path,monkeypatch,missing_capability=True)
    assert not (tmp_path/'run').exists()
    assert not list(tmp_path.glob('.run.amsforge-*'))


def test_required_native_project_cross_cli_and_saved_verification(tmp_path,monkeypatch):
    from tests.backend.cdr_vco_probe import require_tools
    from amsforge.ir import parse_ir_json
    require_tools()
    project,cfg,deck=cross_project(tmp_path)
    out=tmp_path/'native-run'
    assert main(['simulate','--project',str(project),'--bridges',str(cfg),'--testbench',str(deck),'--until-tick','4000','--output-dir',str(out)])==0
    module=parse_ir_json((out/'model.ir.json').read_text())
    state=json.loads((out/'state.json').read_text())
    owned=module.cross_states[0].symbol
    assert next(d['value'] for d in state['declarations'] if d['name']==owned)==4
    assert 'cross(' not in (out/'model.va').read_text()
    from amsforge.verification.source_cross import validate_saved_source_cross
    saved=validate_saved_source_cross(out)
    assert saved['notifications']==4
    report=tmp_path/'verified'
    assert main(['verify',str(out),'--source-cross','--output-dir',str(report)])==0


def test_cross_timeout_publishes_no_success_directory(tmp_path,capsys):
    project,cfg,deck=cross_project(tmp_path)
    data=json.loads(cfg.read_text());data['backends']['ngspice']['wall_timeout_seconds']=1e-9;cfg.write_text(json.dumps(data))
    out=tmp_path/'timeout'
    assert main(['simulate','--project',str(project),'--bridges',str(cfg),'--testbench',str(deck),'--until-tick','4000','--output-dir',str(out)])==1
    assert not out.exists() and not list(tmp_path.glob('.timeout.amsforge-*'))
    assert 'whole-job budget' in capsys.readouterr().err
