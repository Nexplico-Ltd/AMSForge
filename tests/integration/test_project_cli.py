# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import json
from pathlib import Path
import pytest
from amsforge.cli import main
from amsforge.project import load_project
from amsforge.project_commands import compile_project,publish_project_compile
from amsforge.ir import render_ir_json


def fixture(tmp_path,source='module top; integer x=0; initial x=1; endmodule'):
    src=tmp_path/'source.vams';src.write_text(source)
    path=tmp_path/'project.json'
    path.write_text(json.dumps(dict(schema_version='1.0',top='top',sources=['source.vams'])))
    return path


@pytest.mark.parametrize('command',['analyze','compile','simulate'])
def test_project_cli_input_exclusivity(tmp_path,command):
    p=fixture(tmp_path)
    extra=['--emit-ir',str(tmp_path/'out.json')] if command=='compile' else ['--output-dir',str(tmp_path/'out')] if command=='simulate' else []
    assert main([command,*extra])==2
    assert main([command,str(tmp_path/'source.vams'),'--project',str(p),*extra])==2


def test_project_analyze_and_captured_sources(tmp_path,capsys):
    p=fixture(tmp_path)
    assert main(['analyze','--project',str(p),'--format','json'])==0
    assert json.loads(capsys.readouterr().out)['status']=='ok'
    captured=load_project(p)
    (tmp_path/'source.vams').write_text('corrupted after capture')
    ir=compile_project(captured,None)
    assert ir.schema_version=='1.10'
    assert captured.sources[0].sha256


@pytest.mark.parametrize('backend,engine', [
    ('python', None), ('rust-hybrid', 'rust'), ('rust-native', 'rust'),
])
def test_project_cli_forwards_explicit_cosimulation_backend(tmp_path, monkeypatch, backend, engine):
    import amsforge.project_commands as commands
    captured = {}
    def run(args):
        captured.update(backend=args.cosim_backend, engine=args.event_engine)
        return 0
    monkeypatch.setattr(commands, 'run_project_command', run)
    p = fixture(tmp_path)
    argv = ['simulate', '--project', str(p), '--cosim-backend', backend,
            '--output-dir', str(tmp_path/'run')]
    if engine:
        argv.extend(['--event-engine', engine])
    assert main(argv) == 0
    assert captured == {'backend': backend, 'engine': engine}


def test_cosimulation_backend_is_rejected_without_project(tmp_path, capsys):
    source = tmp_path/'source.vams'
    source.write_text('module top; integer x=0; initial x=1; endmodule')
    assert main(['simulate', str(source), '--cosim-backend', 'rust-native',
                 '--output-dir', str(tmp_path/'run')]) == 2
    assert 'requires --project' in capsys.readouterr().err


def test_project_event_only_rejects_cosimulation_backend(tmp_path, capsys):
    p=fixture(tmp_path)
    assert main(['simulate','--project',str(p),'--cosim-backend','rust-native',
                 '--until-tick','3','--output-dir',str(tmp_path/'run')])==1
    assert 'requires a mixed project' in capsys.readouterr().err


def test_native_cli_does_not_fallback_from_explicit_missing_worker(tmp_path,monkeypatch,capsys):
    project,bridges,deck=mixed_fixture(tmp_path)
    missing=tmp_path/'missing-worker'
    monkeypatch.setenv('AMSFORGE_NATIVE_COSIM_WORKER',str(missing))
    output=tmp_path/'run'
    assert main(['simulate','--project',str(project),'--bridges',str(bridges),
        '--testbench',str(deck),'--until-tick','1000','--cosim-backend','rust-native',
        '--output-dir',str(output)])==1
    assert 'Native co-simulation worker is unavailable' in capsys.readouterr().err
    assert not output.exists()
    assert not list(tmp_path.glob('.run.amsforge-*'))


def test_cli_rejects_cosim_backend_event_engine_conflict(tmp_path,capsys):
    project,bridges,deck=mixed_fixture(tmp_path)
    assert main(['simulate','--project',str(project),'--bridges',str(bridges),
        '--testbench',str(deck),'--until-tick','1000','--cosim-backend','rust-native',
        '--event-engine','python','--output-dir',str(tmp_path/'run')])==1
    assert 'conflicts with event engine' in capsys.readouterr().err


def test_project_event_compile_and_streamed_simulate(tmp_path):
    p=fixture(tmp_path)
    dest=tmp_path/'ir.json'
    assert main(['compile','--project',str(p),'--emit-ir',str(dest)])==0
    assert json.loads(dest.read_text())['schema_version']=='1.10'
    assert main(['compile','--project',str(p),'--emit-ir',str(dest)])==1
    out=tmp_path/'run'
    assert main(['simulate','--event-engine','python','--project',str(p),'--until-tick','3','--output-dir',str(out)])==0
    assert (out/'assignments.ndjson').read_text()
    assert json.loads((out/'manifest.json').read_text())['status']=='completed'
    assert not list(tmp_path.glob('.run.amsforge-*'))
    assert main(['simulate','--event-engine','python','--project',str(p),'--until-tick','3','--output-dir',str(out)])==1


def test_project_compile_has_inspectable_artifacts(tmp_path):
    p=fixture(tmp_path,'''module child(a); inout a; electrical a;
      analog begin I(a)<+1e-12*ddt(V(a)); end endmodule
      module top(p); inout p; electrical p; child cap(.a(p)); endmodule''')
    captured=load_project(p)
    for name in ('first','second'):publish_project_compile(captured,None,tmp_path/name)
    expected={'model.ir.json','model.va','model.cir','origin-map.json','manifest.json'}
    assert expected<=set(f.name for f in (tmp_path/'first').iterdir())
    for name in expected:
        assert (tmp_path/'first'/name).read_bytes()==(tmp_path/'second'/name).read_bytes()
    assert 'ddt(' in (tmp_path/'first/model.va').read_text()
    manifest=json.loads((tmp_path/'first/manifest.json').read_text())
    assert manifest['status']=='compiled' and manifest['sources'][0]['sha256']==captured.sources[0].sha256


@pytest.mark.parametrize('source',['module top; initial $random(); endmodule',
 'module top; integer x; initial x=$random(); endmodule'])
def test_invalid_source_publishes_nothing(tmp_path,source):
    p=fixture(tmp_path,source)
    assert main(['compile','--project',str(p),'--backend','ngspice','--output-dir',str(tmp_path/'out')])==1
    assert not (tmp_path/'out').exists()
    assert not list(tmp_path.glob('.out.amsforge-*'))


def test_concurrent_destination_is_not_replaced(tmp_path,monkeypatch):
    import amsforge.project_commands as commands
    p=fixture(tmp_path,'module top(p); inout p; electrical p; analog begin V(p)<+1.0; end endmodule')
    original=commands._publish_new_directory
    dest=tmp_path/'out'
    def race(stage,target):
        target.mkdir();(target/'sentinel').write_text('keep')
        original(stage,target)
    monkeypatch.setattr(commands,'_publish_new_directory',race)
    with pytest.raises(OSError):publish_project_compile(load_project(p),None,dest)
    assert (dest/'sentinel').read_text()=='keep'
    assert not list(tmp_path.glob('.out.amsforge-*'))


def mixed_fixture(tmp_path):
    from tests.bridges.test_sampled_real import sampled_configuration
    p=fixture(tmp_path,'''module top(p); inout p; electrical p; real control_sample,x;
      analog begin I(p)<+1e-12*ddt(V(p)); end initial x=control_sample; endmodule''')
    data=sampled_configuration();data['module']='top'
    data['bridges']['a2d']=[];data['bridges']['d2a']=[]
    data['backends']['ngspice']['a2d']=[];data['backends']['ngspice']['d2a']=[]
    data['backends']['ngspice']['sampled_real'][0]['node']='out'
    config=tmp_path/'bridges.json';config.write_text(json.dumps(data))
    deck=tmp_path/'deck.cir'
    deck.write_text('Project capacitor\npre_osdi model.osdi\n.model af_instance af_model\nN1 out af_instance\n.tran 1e-9 1e-6\n.end\n')
    return p,config,deck


def test_mixed_analysis_checks_subset_without_bridge_execution(tmp_path,capsys):
    p,_,_=mixed_fixture(tmp_path)
    assert main(['analyze','--project',str(p),'--format','json'])==0
    assert json.loads(capsys.readouterr().out)['status']=='ok'
    assert main(['compile','--project',str(p),'--emit-ir',str(tmp_path/'ir.json')])==1
    assert not (tmp_path/'ir.json').exists()


@pytest.mark.parametrize('failure',['tool','sample'])
def test_tool_and_sample_failures_publish_nothing(tmp_path,monkeypatch,failure):
    import amsforge.project_commands as commands
    from types import SimpleNamespace
    from fractions import Fraction
    from amsforge.runtime.cosim_contracts import AnalogArrival
    from amsforge.runtime.sampled_voltage import SampledRealValue
    p,config,deck=mixed_fixture(tmp_path)
    def tool(command,*,cwd,timeout):
        if failure=='tool':return SimpleNamespace(returncode=1,stderr='tool failed',stdout='')
        (cwd/'model.osdi').write_bytes(b'fake osdi')
        return SimpleNamespace(returncode=0,stderr='',stdout='')
    monkeypatch.setattr(commands,'_compile_openvaf',tool)
    lib=tmp_path/'lib.so';lib.write_bytes(b'fake library')
    from tests.backend.test_ngspice_storage import storage_metadata
    Path(str(lib)+'.storage.json').write_text(json.dumps(storage_metadata(lib)))
    monkeypatch.setattr(commands,'_library_path',lambda:lib)
    class BadSample:
        def __init__(self,*args,**kwargs):pass
        def configure_samples(self,bindings):self.bindings=bindings
        def initialize(self,a2d,d2a):return AnalogArrival(Fraction(0),())
        def sample_at(self,time):return (SampledRealValue('sample',1),)
        def close(self):pass
    monkeypatch.setattr(commands,'NgspiceAnalogAdapter',BadSample)
    monkeypatch.setattr(commands, 'run_project_simulation',
                        lambda *a, **kw: commands._run_project_simulation_in_process(*a, **{k: v for k, v in kw.items() if k in {'until_tick', 'config_bytes', 'deck_bytes', 'policy_bytes', 'solver_profile_bytes'}}))
    out=tmp_path/'failed'
    assert main(['simulate','--event-engine','python','--project',str(p),'--bridges',str(config),'--testbench',str(deck),
                 '--until-tick','1000','--output-dir',str(out)])==1
    assert not out.exists() and not list(tmp_path.glob('.failed.amsforge-*'))


@pytest.mark.parametrize('verified', (False, True))
@pytest.mark.parametrize('integral', (False, True))
def test_project_records_verified_native_storage(tmp_path, monkeypatch, capsys, verified, integral):
    import hashlib
    from fractions import Fraction
    from types import SimpleNamespace
    import amsforge.project_commands as commands
    from amsforge.runtime.cosim_contracts import AnalogArrival
    from amsforge.runtime.sampled_voltage import SampledRealValue
    from tests.backend.test_ngspice_storage import storage_metadata
    project, config, deck = mixed_fixture(tmp_path)
    if integral:
        source=tmp_path/'source.vams'
        source.write_text(source.read_text().replace('real control_sample,x;', 'real control_sample,x,phase;').replace('analog begin', 'analog begin phase=idtmod(1.0,0.6,1.0);'))
    library = tmp_path / 'lib.so'; library.write_bytes(b'native fixture')
    metadata = storage_metadata(library)
    sidecar = Path(str(library) + '.storage.json')
    if verified: sidecar.write_text(json.dumps(metadata))
    def compile_model(command, *, cwd, timeout):
        (cwd / 'model.osdi').write_bytes(b'compiled fixture')
        return SimpleNamespace(returncode=0, stdout='', stderr='')
    class SamplingAdapter:
        discontinuity_capability = {'capability': 'external-discontinuity-v1'}
        def __init__(self, *args, **kwargs): self.time = Fraction(0)
        def configure_samples(self, bindings): self.bindings = bindings
        def initialize(self, a2d, d2a): return AnalogArrival(self.time, ())
        def advance(self, limit): self.time=limit; return AnalogArrival(limit, ())
        def sample_at(self, time): return tuple(SampledRealValue(b.id, .9) for b in self.bindings)
        def apply_updates(self, time, updates): pass
        def reevaluate(self, time): return AnalogArrival(time, ())
        def close(self): pass
    monkeypatch.setattr(commands, '_compile_openvaf', compile_model)
    monkeypatch.setattr(commands, '_library_path', lambda: library)
    monkeypatch.setattr(commands, 'NgspiceAnalogAdapter', SamplingAdapter)
    monkeypatch.setattr(commands, 'run_project_simulation',
                        lambda *a, **kw: commands._run_project_simulation_in_process(*a, **{k: v for k, v in kw.items() if k in {'until_tick', 'config_bytes', 'deck_bytes', 'policy_bytes', 'solver_profile_bytes'}}))
    output = tmp_path / 'result'
    status = main(['simulate','--event-engine','python', '--project', str(project), '--bridges', str(config),
                  '--testbench', str(deck), '--until-tick', '1000', '--output-dir', str(output)])
    if not verified:
        assert status == 1
        assert 'bounded-storage' in capsys.readouterr().err
        assert not output.exists()
        assert not list(tmp_path.glob('.result.amsforge-*'))
    else:
        assert status == 0
        manifest = json.loads((output / 'manifest.json').read_text())
        if integral:
            assert manifest['analog_integral_strategy']=='zero-origin-integral-modulo-v1'
            assert len(manifest['generated_integrals'])==1
        else:
            assert 'analog_integral_strategy' not in manifest
        assert manifest['openmp_num_threads'] == __import__('os').environ.get('OMP_NUM_THREADS', 'not configured: runtime default')
        assert manifest['ngspice_storage_capability'] == {
            **metadata, 'manifest_sha256': hashlib.sha256(sidecar.read_bytes()).hexdigest()}
        assert manifest['ngspice_discontinuity_capability'] == SamplingAdapter.discontinuity_capability


def test_frozen_cdr_public_compile_is_deterministic(tmp_path):
    from pathlib import Path
    from amsforge.cli import main
    root=Path(__file__).resolve().parents[2]
    outputs=[tmp_path/'cdr-first',tmp_path/'cdr-second']
    for output in outputs:
        assert main(['compile','--project',str(root/'benchmarks/cdr/project.json'),
          '--bridges',str(root/'benchmarks/cdr/bridges.json'),'--backend','ngspice',
          '--output-dir',str(output)])==0
    for name in ('model.ir.json','origin-map.json','model.va'):
        assert (outputs[0]/name).read_bytes()==(outputs[1]/name).read_bytes()
    assert 'idt(' in (outputs[0]/'model.va').read_text()
    assert 'idtmod(' not in (outputs[0]/'model.va').read_text()
    assert json.loads((outputs[0]/'model.ir.json').read_text())['schema_version']=='1.11'


@pytest.mark.parametrize('damage',['nonfinite','missing_endpoint'])
def test_cdr_invalid_observation_publishes_no_success(tmp_path,monkeypatch,capsys,damage):
    from types import SimpleNamespace
    from fractions import Fraction
    from tests.benchmarks.test_cdr_observations import observations
    from tests.backend.test_ngspice_storage import storage_metadata
    import amsforge.project_commands as commands
    fixture_dir=tmp_path/'fixture';fixture_dir.mkdir()
    observations.__wrapped__(fixture_dir)
    assignments=[json.loads(line) for line in (fixture_dir/'assignments.ndjson').read_text().splitlines()]
    def compile_model(command,*,cwd,timeout):
        (cwd/'model.osdi').write_bytes(b'fixture OSDI')
        return SimpleNamespace(returncode=0,stdout='',stderr='')
    library=tmp_path/'library.so';library.write_bytes(b'fixture library')
    Path(str(library)+'.storage.json').write_text(json.dumps(storage_metadata(library)))
    class Observations:
        discontinuity_capability = None
        def __init__(self,*args,**kwargs):pass
        def close(self):pass
        def voltage_at(self,node,time):return float('nan') if damage=='nonfinite' and time==Fraction(1,10**9) else .9
    class Coordinator:
        def __init__(self,*args,**kwargs):self.options=kwargs
        def run(self):
            for record in assignments:
                record={**record,'tick':Fraction(**record['time'])}
                self.options['assignment_sink'].append(record)
            for time in self.options['observation_times']:
                if damage=='missing_endpoint' and time==Fraction(4096,10**9):continue
                self.options['on_observation'](time)
            return SimpleNamespace()
    monkeypatch.setattr(commands,'_compile_openvaf',compile_model)
    monkeypatch.setattr(commands,'_library_path',lambda:library)
    monkeypatch.setattr(commands,'NgspiceAnalogAdapter',Observations)
    monkeypatch.setattr(commands,'CosimCoordinator',Coordinator)
    monkeypatch.setattr(commands,'serialize_mixed_artifacts',lambda *args:{})
    monkeypatch.setattr(commands,'_probe_tool_version',lambda *args:'fixture tool')
    monkeypatch.setattr(commands, 'run_project_simulation',
                        lambda *a, **kw: commands._run_project_simulation_in_process(*a, **{k: v for k, v in kw.items() if k in {'until_tick', 'config_bytes', 'deck_bytes', 'policy_bytes', 'solver_profile_bytes'}}))
    root=Path(__file__).resolve().parents[2]/'benchmarks/cdr';output=tmp_path/'invalid'
    assert main(['simulate','--event-engine','python','--project',str(root/'project.json'),'--bridges',str(root/'bridges.json'),
                 '--testbench',str(root/'testbench.cir'),'--until-tick','4096000000','--output-dir',str(output)])==1
    diagnostic=capsys.readouterr().err
    assert ('Out of range float values are not JSON compliant' if damage=='nonfinite' else 'missing Vctrl grid endpoint') in diagnostic
    assert not output.exists() and not list(tmp_path.glob('.invalid.amsforge-*'))


def solver_input(tmp_path):
    path=tmp_path/'solver profile.json'
    path.write_bytes(b'{"schema_version":"1.0","backend":"ngspice","options":{"reltol":1e-6,"abstol":1e-12,"vntol":1e-9}}\n')
    return path


@pytest.mark.parametrize('command',['analyze','compile','simulate'])
def test_solver_profile_cli_scope(tmp_path,command):
    p=fixture(tmp_path)
    args=[command,'--project',str(p),'--solver-profile',str(solver_input(tmp_path))]
    if command=='compile': args+=['--emit-ir',str(tmp_path/'ir')]
    if command=='simulate': args+=['--output-dir',str(tmp_path/'out')]
    assert main(args)==2


@pytest.mark.parametrize('damage',['invalid','deep-json','conflict','opt-conflict','comment-continuation'])
def test_profile_validation_precedes_tools(tmp_path,monkeypatch,damage):
    import amsforge.project_commands as commands
    p,config,deck=mixed_fixture(tmp_path)
    profile=solver_input(tmp_path)
    if damage=='invalid':profile.write_text('{}')
    elif damage=='deep-json':profile.write_bytes(b'[' * 10000 + b'0' + b']' * 10000)
    else:
        card = {'conflict':'.options reltol=1e-6', 'opt-conflict':'.opt reltol=1e-6',
                'comment-continuation':'.options method=trap\n# ignored\n+ reltol=1e-6'}[damage]
        deck.write_text(deck.read_text().replace('.end',card+'\n.end'))
    monkeypatch.setattr(commands,'_compile_openvaf',lambda *a,**k:pytest.fail('tool started before profile validation'))
    output=tmp_path/'out'
    assert main(['simulate','--event-engine','python','--project',str(p),'--bridges',str(config),'--testbench',str(deck),
        '--solver-profile',str(profile),'--until-tick','1000','--output-dir',str(output)])==1
    assert not output.exists()


@pytest.mark.parametrize('audit_error',[False,True])
def test_solver_profile_bytes_captured_once(tmp_path,monkeypatch,audit_error):
    from fractions import Fraction
    from types import SimpleNamespace
    import hashlib
    import amsforge.project_commands as commands
    from amsforge.backends.ngspice.runtime_deck import prepare_runtime_deck
    from amsforge.runtime.cosim_contracts import AnalogArrival,CosimError
    from amsforge.runtime.sampled_voltage import SampledRealValue
    from tests.backend.test_ngspice_storage import storage_metadata
    p,config,deck=mixed_fixture(tmp_path)
    profile=solver_input(tmp_path); original=profile.read_bytes()
    library=tmp_path/'lib.so';library.write_bytes(b'fixture library')
    Path(str(library)+'.storage.json').write_text(json.dumps(storage_metadata(library)))
    def compile_model(command,*,cwd,timeout):
        profile.unlink()
        (cwd/'model.osdi').write_bytes(b'fixture osdi')
        return SimpleNamespace(returncode=0,stdout='',stderr='')
    class Adapter:
        discontinuity_capability = {'capability': 'external-discontinuity-v1'}
        def __init__(self,deck,backend,**kwargs):
            self.runtime_deck_bytes=prepare_runtime_deck(Path(deck).read_bytes(),max_step_seconds=backend.max_step_seconds,save_none=True,precision=backend.solver_precision)
            self.solver_readback_bytes=b'stdout reltol = 1e-6\nstdout abstol = 1e-12\nstdout vntol = 1e-9\n'
            self.solver_observed_options=backend.solver_precision.options()
        def configure_samples(self,bindings):self.bindings=bindings
        def initialize(self,*args):
            if audit_error:raise CosimError('audit mismatch')
            return AnalogArrival(Fraction(0),())
        def sample_at(self,time):return tuple(SampledRealValue(b.id,.9) for b in self.bindings)
        def advance(self,limit):return AnalogArrival(limit,())
        def apply_updates(self,*args):pass
        def reevaluate(self,time):return AnalogArrival(time,())
        def close(self):pass
    monkeypatch.setattr(commands,'_compile_openvaf',compile_model)
    monkeypatch.setattr(commands,'_library_path',lambda:library)
    monkeypatch.setattr(commands,'NgspiceAnalogAdapter',Adapter)
    monkeypatch.setattr(commands, 'run_project_simulation',
                        lambda *a, **kw: commands._run_project_simulation_in_process(*a, **{k: v for k, v in kw.items() if k in {'until_tick', 'config_bytes', 'deck_bytes', 'policy_bytes', 'solver_profile_bytes'}}))
    output=tmp_path/'out'
    status=main(['simulate','--event-engine','python','--project',str(p),'--bridges',str(config),'--testbench',str(deck),'--solver-profile',str(profile),'--until-tick','1000','--output-dir',str(output)])
    if audit_error:
        assert status==1 and not output.exists()
        assert not list(tmp_path.glob('.out.amsforge-*'))
        return
    assert status==0
    assert (output/'inputs/solver-profile.json').read_bytes()==original
    manifest=json.loads((output/'manifest.json').read_bytes())
    assert manifest['schema_version']=='1.0'
    assert manifest['ngspice_solver']['observed_options']=={'reltol':1e-6,'abstol':1e-12,'vntol':1e-9}
    for name,digest in manifest['ngspice_solver']['artifacts'].items():
        assert hashlib.sha256((output/name).read_bytes()).hexdigest()==digest
    assert (output/'testbench.cir').read_bytes()==deck.read_bytes()


@pytest.mark.parametrize('source',['module top; integer x=0; initial x=1; endmodule','module top(p); inout p; electrical p; analog I(p)<+V(p); endmodule'])
def test_solver_profile_rejects_nonmixed_project(tmp_path,source):
    p=fixture(tmp_path,source)
    deck=tmp_path/'deck.cir';deck.write_text('Nonmixed\n.tran 1e-9 1e-6\n.end\n')
    bridge=tmp_path/'bridge.json'
    from tests.bridges.test_sampled_real import sampled_configuration
    data=sampled_configuration();data['module']='top';bridge.write_text(json.dumps(data))
    out=tmp_path/'out'
    assert main(['simulate','--event-engine','python','--project',str(p),'--bridges',str(bridge),'--testbench',str(deck),'--solver-profile',str(solver_input(tmp_path)),'--until-tick','1000','--output-dir',str(out)])==1
    assert not out.exists()
