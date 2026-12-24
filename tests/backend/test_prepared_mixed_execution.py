# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Prepared reference execution preserves semantics without rerunning the frontend."""
from dataclasses import replace
from fractions import Fraction
import json
import os
from pathlib import Path
from types import SimpleNamespace
import pytest
from amsforge.project import load_project
from amsforge.project_job_protocol import capture_job
from amsforge.bridges.config import parse_bridge_config
from tests.integration.test_project_cli import mixed_fixture


def job_fixture(tmp_path,*,probes=0):
    from amsforge.cli import main
    project,config,deck=mixed_fixture(tmp_path)
    if probes:
        source=tmp_path/'source.vams'
        text=source.read_text().replace('real control_sample,x;',
            'real control_sample,x; '+ ' '.join(f'integer x{i}=0;' for i in range(probes)))
        source.write_text(text)
        request=tmp_path/'probes.json';request.write_text(json.dumps(dict(schema_version='1.0',
            probes=[dict(select=f'top.x{i}',operation='event_value') for i in range(probes)])))
        plan=tmp_path/'plan.json'
        assert main(['probe','validate','--project',str(project),'--bridges',str(config),
                     '--testbench',str(deck),'--config',str(request),'--output',str(plan)])==0
        policy=tmp_path/'recording-policy.json'
        policy.write_text('{"schema_version":"1.0","accepted_analog_samples":false}')
    return capture_job(load_project(project),config.read_bytes(),deck.read_bytes(),None,None,1000,
        tmp_path/'public','paired-1',config_path=config,deck_path=deck,
        probe_plan_bytes=plan.read_bytes() if probes else None,
        recording_policy_bytes=policy.read_bytes() if probes else None,
        probe_plan_path=plan if probes else None,recording_policy_path=policy if probes else None)


def external_fixture(tmp_path,monkeypatch):
    import amsforge.project_commands as commands
    from amsforge.runtime.cosim_contracts import AnalogArrival
    from amsforge.runtime.sampled_voltage import SampledRealValue
    calls=[]
    def compile_model(args,*,cwd,timeout):
        calls.append(cwd);(cwd/'model.osdi').write_bytes(b'compiled fixture')
        return SimpleNamespace(returncode=0,stdout='',stderr='')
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
    monkeypatch.setattr(commands,'_library_path',lambda:tmp_path/'lib.so')
    monkeypatch.setattr(commands,'verify_storage_capability',lambda path:
        dict(library_sha256='a'*64,capability='circuit-scoped-save-none-v2'))
    return Adapter,calls


def scientific_equal(left,right):
    for name in ('model.ir.json','state.json','events.ndjson','assignments.ndjson',
                 'synchronization.ndjson','sampled-voltages.ndjson','voltages.ndjson'):
        assert (left/name).read_bytes()==(right/name).read_bytes(),name
    if (left/'probe-observations.ndjson.gz').exists():
        assert (left/'probe-observations.ndjson.gz').read_bytes()==(right/'probe-observations.ndjson.gz').read_bytes()


@pytest.mark.parametrize('probes',[0,16])
@pytest.mark.parametrize('event_engine',['python','rust'])
def test_prepared_reference_matches_shipping_outputs(tmp_path,monkeypatch,probes,event_engine):
    if event_engine=='rust':pytest.importorskip('amsforge_rust_runtime')
    from amsforge.prepared_mixed.prepare import prepare_mixed,write_prepared_bundle,read_prepared_bundle
    import amsforge.project_commands as commands
    job=job_fixture(tmp_path,probes=probes);Adapter,calls=external_fixture(tmp_path,monkeypatch)
    config=parse_bridge_config(job.config_bytes.decode(),str(job.config_path))
    baseline=tmp_path/'baseline'
    commands._run_project_simulation_in_process(job.project,config,baseline,until_tick=job.until_tick,
        config_bytes=job.config_bytes,deck_bytes=job.deck_bytes,event_engine=event_engine,adapter_factory=Adapter,
        probe_plan_bytes=job.probe_plan_bytes,recording_policy_bytes=job.recording_policy_bytes,
        probe_plan_path=job.probe_plan_path,recording_policy_path=job.recording_policy_path)
    prepared=prepare_mixed(job)
    descriptor=write_prepared_bundle(tmp_path/'prepared',prepared,nonce=job.nonce)
    def no_frontend(*args,**kwargs):raise AssertionError('worker reran frontend/preparation')
    monkeypatch.setattr(commands,'_prepared',no_frontend)
    monkeypatch.setattr(commands,'_artifacts',no_frontend)
    monkeypatch.setattr(commands,'prepare_saved_recording',no_frontend)
    restored=read_prepared_bundle(descriptor)
    if event_engine=='rust':
        import amsforge.runtime.rust_core.physical_adapter as adapter
        monkeypatch.setattr(adapter,'lower_physical',no_frontend)
    assert restored.job==job and restored.module==prepared.module
    result=tmp_path/'prepared-result'
    commands._run_project_simulation_in_process(job.project,config,result,until_tick=job.until_tick,
        config_bytes=job.config_bytes,deck_bytes=job.deck_bytes,event_engine=event_engine,adapter_factory=Adapter,
        probe_plan_bytes=job.probe_plan_bytes,recording_policy_bytes=job.recording_policy_bytes,
        probe_plan_path=job.probe_plan_path,recording_policy_path=job.recording_policy_path,
        prepared_execution=restored)
    scientific_equal(baseline,result)
    assert len(calls)==2


def test_prepared_run_survives_source_removal(tmp_path,monkeypatch):
    from amsforge.prepared_mixed.prepare import prepare_mixed,write_prepared_bundle,read_prepared_bundle
    from amsforge.prepared_mixed.python_worker import run_prepared_python
    import amsforge.prepared_mixed.python_worker as worker
    job=job_fixture(tmp_path);Adapter,_=external_fixture(tmp_path,monkeypatch)
    descriptor=write_prepared_bundle(tmp_path/'prepared',prepare_mixed(job),nonce=job.nonce)
    for source in job.project.sources:source.path.unlink()
    job.project.manifest_path.unlink();job.config_path.unlink();job.deck_path.unlink()
    assert read_prepared_bundle(descriptor).job==job
    monkeypatch.setattr(worker,'SupervisedNgspiceAdapter',Adapter)
    read_fd,write_fd=os.pipe()
    try:
        result=tmp_path/'result';record=tmp_path/'terminal.json'
        assert run_prepared_python(descriptor,result,record,read_fd,event_engine='python')==0
    finally:os.close(read_fd);os.close(write_fd)
    terminal=json.loads(record.read_bytes())
    assert terminal['status']=='success' and terminal['nonce']=='paired-1'
    assert terminal['input_sha256']['project']==job.project.manifest_sha256
    values=json.loads((result/'state.json').read_bytes())['declarations']
    assert any(v['value']==0.9 for v in values)


def test_preparation_reuses_captured_frontend_result(tmp_path,monkeypatch):
    import amsforge.project_commands as commands
    from amsforge.prepared_mixed.prepare import prepare_mixed
    job=job_fixture(tmp_path)
    prepared=commands._prepared(job.project,parse_bridge_config(job.config_bytes.decode(),str(job.config_path)))
    monkeypatch.setattr(commands,'_prepared',lambda *args: (_ for _ in ()).throw(AssertionError('frontend rerun')))
    result=prepare_mixed(job,prepared=prepared)
    assert result.module==prepared[1]


def test_prepared_reader_returns_digest_of_owned_descriptor_bytes(tmp_path):
    import hashlib
    from amsforge.prepared_mixed.prepare import prepare_mixed,read_prepared_bundle,write_prepared_bundle
    job=job_fixture(tmp_path)
    descriptor=write_prepared_bundle(tmp_path/'bundle',prepare_mixed(job),nonce=job.nonce)
    _,digest=read_prepared_bundle(descriptor,with_digest=True)
    assert digest==hashlib.sha256(descriptor.read_bytes()).hexdigest()


def test_prepared_source_cross_canonicalizes_relative_bridge_identity(tmp_path,monkeypatch):
    import tests.integration.test_source_cross_cli as source_cli
    import amsforge.project_commands as commands
    from amsforge.bridges.config import parse_bridge_config
    import amsforge.prepared_mixed.prepare as preparation
    _,project,_,_=source_cli.scripted_run(tmp_path,monkeypatch,feedback=True)
    monkeypatch.chdir(tmp_path)
    config_path=Path('bridges.json')
    deck_path=Path('testbench.cir')
    config_bytes=config_path.read_bytes();deck_bytes=deck_path.read_bytes()
    relative_config=parse_bridge_config(config_bytes.decode(),str(config_path))
    class PreparedStop(Exception):pass
    def inspect_preparation(job,*,prepared):
        assert prepared[2].bridges[0].config_path==str(config_path.resolve())
        raise PreparedStop
    monkeypatch.setattr(preparation,'prepare_mixed',inspect_preparation)
    from amsforge.project import load_project
    project_input=load_project(Path('project.json'))
    with pytest.raises(PreparedStop):
        commands._run_project_simulation_supervised(project_input,relative_config,(tmp_path/'public').resolve(),
            until_tick=4000,config_bytes=config_bytes,deck_bytes=deck_bytes,started_monotonic=__import__('time').monotonic(),
            config_path=config_path,deck_path=deck_path,cosim_backend='python')


def test_python_eligibility_is_not_narrowed_by_native_lowering(tmp_path,monkeypatch):
    import amsforge.prepared_mixed.prepare as preparation
    from amsforge.runtime.event_values import EventExecutionError
    job=job_fixture(tmp_path)
    def unsupported(module,*args):raise EventExecutionError('unsupported native fixture',module.span)
    monkeypatch.setattr(preparation,'lower_physical',unsupported)
    result=preparation.prepare_mixed(job)
    assert result.physical_program is None
    assert result.native_diagnostics[0].message=='unsupported native fixture'
    assert result.event_module.event_processes


@pytest.mark.parametrize('damage',['changed-bytes','symlink','unlisted-file','duplicate-json'])
def test_invalid_prepared_input_cannot_publish(tmp_path,damage):
    from amsforge.prepared_mixed.prepare import prepare_mixed,write_prepared_bundle,read_prepared_bundle
    job=job_fixture(tmp_path)
    descriptor=write_prepared_bundle(tmp_path/'prepared',prepare_mixed(job),nonce=job.nonce)
    data=json.loads(descriptor.read_bytes());path=descriptor.parent/data['prepared']['runtime']
    if damage=='changed-bytes':path.write_bytes(b'{}')
    elif damage=='symlink':
        other=tmp_path/'other';other.write_bytes(path.read_bytes());path.unlink();path.symlink_to(other)
    elif damage=='unlisted-file':(descriptor.parent/'unlisted').write_text('not captured')
    else:descriptor.write_text(descriptor.read_text().replace('"nonce":','"nonce":"duplicate","nonce":',1))
    with pytest.raises(ValueError):read_prepared_bundle(descriptor)
    assert not job.output.exists()


def test_symlink_in_ancestor_of_prepared_root_is_refused(tmp_path):
    from amsforge.prepared_mixed.prepare import prepare_mixed,write_prepared_bundle,read_prepared_bundle
    real=tmp_path/'real';real.mkdir()
    job=job_fixture(real)
    descriptor=write_prepared_bundle(real/'prepared',prepare_mixed(job),nonce=job.nonce)
    alias=tmp_path/'alias';alias.symlink_to(real,target_is_directory=True)
    with pytest.raises(ValueError):read_prepared_bundle(alias/'prepared'/descriptor.name)


def test_oversized_descriptor_does_not_allocate_its_file_size(tmp_path):
    import subprocess,sys
    from amsforge.prepared_mixed.prepare import prepare_mixed,write_prepared_bundle
    job=job_fixture(tmp_path)
    descriptor=write_prepared_bundle(tmp_path/'prepared',prepare_mixed(job),nonce=job.nonce)
    with descriptor.open('r+b') as stream:stream.truncate(2**32)
    script="""import resource,sys
resource.setrlimit(resource.RLIMIT_AS,(512*1024**2,512*1024**2))
from amsforge.prepared_mixed.prepare import read_prepared_bundle
try:read_prepared_bundle(sys.argv[1])
except ValueError:sys.exit(0)
except MemoryError:sys.exit(2)
sys.exit(3)
"""
    result=subprocess.run([sys.executable,'-c',script,str(descriptor)],capture_output=True,text=True,timeout=20)
    assert result.returncode==0,result.stderr


def test_prepared_native_refusal_precedes_extension_or_tool_loading(tmp_path,monkeypatch):
    import amsforge.prepared_mixed.prepare as preparation
    import amsforge.project_commands as commands
    from amsforge.runtime.event_values import EventExecutionError
    job=job_fixture(tmp_path)
    def unsupported(module,*args):raise EventExecutionError('unsupported native fixture',module.span)
    monkeypatch.setattr(preparation,'lower_physical',unsupported)
    prepared=preparation.prepare_mixed(job)
    config=parse_bridge_config(job.config_bytes.decode(),str(job.config_path))
    with pytest.raises(EventExecutionError,match='unsupported native fixture'):
        commands._run_project_simulation_in_process(job.project,config,tmp_path/'result',until_tick=job.until_tick,
            config_bytes=job.config_bytes,deck_bytes=job.deck_bytes,event_engine='rust',prepared_execution=prepared)
    assert not (tmp_path/'result').exists()


@pytest.mark.parametrize('field',['period','horizon','tolerance','limit','external_symbols'])
def test_cached_native_program_cannot_change_runtime_policy(tmp_path,field):
    from amsforge.prepared_mixed.prepare import prepare_mixed
    from amsforge.runtime.rust_core.physical_adapter import RustPhysicalSession
    job=job_fixture(tmp_path);prepared=prepare_mixed(job)
    data=json.loads(prepared.physical_program.payload)
    data['physical'][field]={'period':['1','7'],'horizon':['0','1'],'tolerance':['1','7'],
        'limit':'1','external_symbols':[]}[field]
    changed=replace(prepared.physical_program,payload=json.dumps(data).encode())
    with pytest.raises(ValueError,match='does not match runtime'):
        RustPhysicalSession(prepared.event_module,prepared.runtime,
            tuple(b.symbol for b in prepared.resolved.bridges if b.direction in ('a2d','sampled_real')),
            prepared_program=changed)


def test_prepared_source_cross_matches_shipping_and_offline_replay(tmp_path,monkeypatch):
    from amsforge.prepared_mixed.prepare import prepare_mixed,write_prepared_bundle,read_prepared_bundle
    import tests.integration.test_source_cross_cli as source_cli
    import amsforge.project_commands as commands
    from amsforge.verification.source_cross import validate_saved_source_cross
    original=source_cli._run_project_simulation_in_process
    factories=[]
    def capture(*args,**kwargs):
        factories.append(kwargs['adapter_factory'])
        return original(*args,**kwargs)
    monkeypatch.setattr(source_cli,'_run_project_simulation_in_process',capture)
    baseline,project,config,module=source_cli.scripted_run(tmp_path,monkeypatch,feedback=True,recording=True)
    cfg=tmp_path/'bridges.json';deck=tmp_path/'testbench.cir'
    # The helper's recording plan is generated as a captured in-memory artifact.
    from amsforge.probes.codec import render_probe_artifact
    from amsforge.probes.recording.reader import RecordingReader
    recorded=RecordingReader(baseline).metadata
    plan_bytes=render_probe_artifact(recorded.plan).encode()
    policy_bytes=b'{"schema_version":"1.0","accepted_analog_samples":false}'
    job=capture_job(project,cfg.read_bytes(),deck.read_bytes(),None,None,4000,tmp_path/'public','paired-cross',
        config_path=cfg,deck_path=deck,probe_plan_bytes=plan_bytes,recording_policy_bytes=policy_bytes)
    prepared=prepare_mixed(job)
    descriptor=write_prepared_bundle(tmp_path/'prepared',prepared,nonce=job.nonce)
    restored=read_prepared_bundle(descriptor)
    result=tmp_path/'prepared-result'
    commands._run_project_simulation_in_process(project,config,result,until_tick=4000,
        config_bytes=job.config_bytes,deck_bytes=job.deck_bytes,event_engine='python',adapter_factory=factories[0],
        probe_plan_bytes=plan_bytes,recording_policy_bytes=policy_bytes,prepared_execution=restored)
    scientific_equal(baseline,result)
    assert validate_saved_source_cross(result)['status']=='verified'


def rehash_payload(descriptor,name,edit):
    import hashlib
    root=json.loads(descriptor.read_bytes());relative=root['prepared'][name];path=descriptor.parent/relative
    value=json.loads(path.read_bytes());edit(value)
    content=json.dumps(value).encode();path.write_bytes(content)
    root['assets'][relative]['size']=len(content)
    root['assets'][relative]['sha256']=hashlib.sha256(content).hexdigest()
    descriptor.write_text(json.dumps(root))


@pytest.mark.parametrize('damage',['capability-omission','changed-policy','wrong-bindings','compiled-model'])
def test_rehashed_preparation_cannot_change_execution_contract(tmp_path,damage):
    from amsforge.prepared_mixed.prepare import prepare_mixed,write_prepared_bundle,read_prepared_bundle
    job=job_fixture(tmp_path)
    descriptor=write_prepared_bundle(tmp_path/'prepared',prepare_mixed(job),nonce=job.nonce)
    if damage=='capability-omission':
        rehash_payload(descriptor,'runtime',lambda data:data.update(required_capabilities=[]))
    elif damage=='changed-policy':
        rehash_payload(descriptor,'runtime',lambda data:data.update(max_same_time_iterations={'$integer':'1'}))
    elif damage=='wrong-bindings':
        rehash_payload(descriptor,'runtime',lambda data:data.update(sampled_real=[]))
    else:
        rehash_payload(descriptor,'artifacts',lambda data:data.update({'model.osdi':data['model.va']}))
    with pytest.raises(ValueError):read_prepared_bundle(descriptor)


@pytest.mark.parametrize('payload_name',['backend','runtime','manifest_seed','artifacts','observations','source_spans'])
def test_payload_root_type_errors_are_input_diagnostics(tmp_path,payload_name):
    import hashlib
    from amsforge.prepared_mixed.prepare import prepare_mixed,write_prepared_bundle,read_prepared_bundle
    job=job_fixture(tmp_path)
    descriptor=write_prepared_bundle(tmp_path/'prepared',prepare_mixed(job),nonce=job.nonce)
    data=json.loads(descriptor.read_bytes());relative=data['prepared'][payload_name]
    (descriptor.parent/relative).write_bytes(b'null')
    data['assets'][relative].update(size=4,sha256=hashlib.sha256(b'null').hexdigest())
    descriptor.write_text(json.dumps(data))
    with pytest.raises(ValueError):read_prepared_bundle(descriptor)
