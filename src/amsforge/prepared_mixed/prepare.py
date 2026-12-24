# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Capture preparation once; reconstruct validated records without source parsing."""
from dataclasses import replace, asdict
from fractions import Fraction
import hashlib
import json
import os
from pathlib import Path
import stat
from .model import (PreparedAsset,PreparedReferences,PreparedDescriptor,PreparedMixedExecution,
                    PreparedDiagnostic,ObservationSpec)
from .codec import (canonical_json,strict_json,parse_descriptor,descriptor_bytes,safe_asset_path,
                    require_capabilities,encode_prepared_time,decode_prepared_time)
from .payload import pack,unpack,construct,backend_from_data,bridges_from_data,recording_from_data
from amsforge.runtime.rust_core.physical_lower import lower_physical
from amsforge.runtime.rust_core.lower import LoweredProgram
from amsforge.runtime.event_values import EventExecutionError
from amsforge.runtime.physical_time import CosimConfig
from amsforge.ir.codec import render_ir_json,parse_ir_json,_span_from_data

_CAPABILITIES={'mixed-v1','source-cross-v1','recording-v1','cdr-v1','solver-v1','sampled-real-v1'}


def _sha(content):return hashlib.sha256(content).hexdigest()


def prepare_mixed(job, *, prepared=None):
    from amsforge import project_commands as commands
    from amsforge.bridges.config import parse_bridge_config
    from amsforge.ir.partition import partition_mixed_ir
    from amsforge.probes.inventory import ProbeContext
    from amsforge.probes.recording.project import prepare_saved_recording
    from amsforge.probes.recording.model import RequestedGrid
    from amsforge.backends.ngspice.cosim_config import (NgspiceA2DConfig,NgspiceD2AChannel,
        NgspiceSampledRealChannel,NgspiceCosimConfig)
    from amsforge.backends.ngspice.solver_profile import parse_solver_profile
    from amsforge.backends.ngspice.runtime_deck import validate_solver_deck,source_cross_stop_seconds
    from amsforge.backends.ngspice.source_cross import resolve_bound_source_cross
    config=parse_bridge_config(job.config_bytes.decode(),str(job.config_path or '<captured-bridges>'))
    design,module,resolved=commands._prepared(job.project,config) if prepared is None else prepared
    if not module.analog_processes or not module.event_processes:
        raise ValueError('prepared execution requires a supported mixed project')
    if type(job.until_tick) is not int or job.until_tick<0:raise ValueError('invalid prepared horizon')
    parts=partition_mixed_ir(module)
    runtime=CosimConfig(config.tick_period_seconds,config.tick_period_seconds*job.until_tick,
        config.event_time_tolerance_seconds,config.max_same_time_iterations,config.max_events_per_time)
    rendered=commands._artifacts(design,module,resolved)
    commands._validate_mixed_deck(job.deck_bytes,rendered['model.cir'])
    precision=parse_solver_profile(job.solver_profile_bytes) if job.solver_profile_bytes is not None else None
    validate_solver_deck(job.deck_bytes,precision)
    cross=resolve_bound_source_cross(module,resolved,job.deck_bytes) if module.cross_events else ()
    state_nodes=commands._state_nodes(module,job.deck_bytes)
    outputs,inputs=commands.bound_model_observation_nodes(module,job.deck_bytes)
    by_channel={b.channel:b for b in resolved.bridges if b.direction=='a2d'}
    backend=NgspiceCosimConfig(
        tuple(NgspiceA2DConfig(by_channel[e.channel].id,e.node,by_channel[e.channel].threshold,
            by_channel[e.channel].hysteresis,by_channel[e.channel].edge_direction,e.observation)
            for e in config.a2d_endpoints),
        tuple(NgspiceD2AChannel(e.channel,e.source_name,e.source_kind) for e in config.d2a_endpoints),
        config.max_step_seconds,config.wall_timeout_seconds,None,
        tuple(NgspiceSampledRealChannel(e.channel,e.node) for e in config.sampled_real_endpoints),
        state_nodes,outputs,inputs,precision,cross)
    recording=prepare_saved_recording(ProbeContext(design,module,resolved),
        plan_bytes=job.probe_plan_bytes,policy_bytes=job.recording_policy_bytes,deck_bytes=job.deck_bytes,
        horizon=runtime.until_seconds,plan_path=job.probe_plan_path,policy_path=job.recording_policy_path)
    externals=tuple(b.target for b in parts.a2d+parts.sampled_real)
    try:program=lower_physical(parts.event,runtime,externals);diagnostics=();spans=program.spans
    except EventExecutionError as exc:
        program=None;spans=(module.span,)
        diagnostics=(PreparedDiagnostic('unsupported',str(exc),exc.span),)
    manifest=commands._manifest(job.project,design,module,status='completed',config_bytes=job.config_bytes,
        deck_bytes=job.deck_bytes,policy_bytes=job.policy_bytes,
        backend_metadata=commands._artifact_integral_provenance(rendered))
    artifacts={name:content.encode() for name,content in rendered.items()}
    source_inputs={};cdr_inputs={};source_path=None;stop=None
    if module.cross_events:
        from amsforge.verification.source_cross import capture_source_cross_inputs
        captured=capture_source_cross_inputs(job.project,job.config_bytes,job.deck_bytes,job.policy_bytes,job.solver_profile_bytes)
        artifacts.update(captured);source_inputs={name:name for name in captured}
        manifest['source_cross_input_evidence']={'schema_version':'1.0','artifacts':{n:_sha(b) for n,b in captured.items()}}
        paths={b.config_path for b in config.bridges}
        if len(paths)>1:raise ValueError('source cross configuration has inconsistent source paths')
        source_path=next(iter(paths),None)
        cards=[line.split() for line in job.deck_bytes.decode().splitlines()
               if line.split() and line.split()[0].casefold()=='.tran']
        if len(cards)!=1 or len(cards[0])<3:raise ValueError('source cross requires one finite transient stop')
        stop=source_cross_stop_seconds(cards[0][2])
    control=node=ui=None;times=()
    if config.cdr_observations:
        if module.name!='cdr_top' or runtime.until_seconds!=Fraction(4096,10**9):
            raise ValueError('CDR observations require cdr_top and the full 4096 UI horizon')
        from amsforge.cdr_evidence import capture_cdr_inputs
        captured=capture_cdr_inputs(job.project,bridge_bytes=job.config_bytes,deck_bytes=job.deck_bytes,
            policy_bytes=job.policy_bytes,solver_profile_bytes=job.solver_profile_bytes)
        artifacts.update(captured);cdr_inputs={name:name for name in captured}
        manifest['cdr_input_evidence']={'schema_version':'1.0','artifacts':{n:_sha(b) for n,b in captured.items()}}
        aliases={v['qualified']:v['symbol'] for v in json.loads(rendered['origin-map.json'])['symbols']}
        control=aliases['cdr_top.control'];ui=Fraction(1,10**9)
        deck_nodes=[line.split()[1:-1] for line in job.deck_bytes.decode().splitlines()
                    if line.split() and line.split()[0].casefold()=='n1'][0]
        node=deck_nodes[parts.analog.ports.index(control)]
        if node not in state_nodes:raise ValueError('CDR Vctrl must have validated derivative-backed state')
        times=RequestedGrid(Fraction(0),ui,runtime.until_seconds)
    observations=ObservationSpec(config.cdr_observations,ui,control,node,times,
        'recording' if recording else None,source_path,stop,tuple(source_inputs.items()),tuple(cdr_inputs.items()))
    return PreparedMixedExecution(job,module,parts.event,resolved,program,diagnostics,spans,backend,runtime,
        recording,canonical_json(manifest),tuple(sorted(artifacts.items())),observations)


def write_prepared_bundle(directory,prepared,*,nonce):
    from amsforge.performance.codec import request_bytes
    directory=Path(directory);directory.mkdir(mode=0o700)
    assets={};refs={}
    def store(path,content,role='prepared',logical=None,resolved=None):
        safe_asset_path(path);target=directory/path;target.parent.mkdir(parents=True,exist_ok=True)
        target.write_bytes(content)
        assets[path]=PreparedAsset(_sha(content),len(content),role,logical,str(resolved) if resolved is not None else None)
        return path
    job=prepared.job
    project_data=strict_json(job.project.manifest_content)
    source_paths=[]
    for i,(source,logical) in enumerate(zip(job.project.sources,project_data['sources'])):
        source_paths.append(store(f'inputs/source-{i}.vams',source.content,'source',logical,source.path))
    store('inputs/project.json',job.project.manifest_content,'project',str(job.project.manifest_path),job.project.manifest_path)
    for role,content,path in [('bridges',job.config_bytes,job.config_path),('deck',job.deck_bytes,job.deck_path),
        ('policy',job.policy_bytes,job.policy_path),('solver',job.solver_profile_bytes,job.solver_profile_path),
        ('probe-plan',job.probe_plan_bytes,job.probe_plan_path),('recording-policy',job.recording_policy_bytes,job.recording_policy_path)]:
        if content is not None:store('inputs/'+role,content,role,str(path) if path is not None else None,path)
    for name,content in prepared.artifacts:store('artifacts/'+name,content)
    program={'schema_version':'1.0','status':'supported' if prepared.physical_program else 'unsupported',
             'program':strict_json(prepared.physical_program.payload) if prepared.physical_program else None,
             'diagnostics':[asdict(d) for d in prepared.native_diagnostics]}
    requirements=['mixed-v1']
    for active,name in [(bool(prepared.module.cross_events),'source-cross-v1'),(prepared.recording is not None,'recording-v1'),
        (prepared.observations.cdr_observations,'cdr-v1'),(job.solver_profile_bytes is not None,'solver-v1'),
        (bool(prepared.backend.sampled_real),'sampled-real-v1')]:
        if active:requirements.append(name)
    from amsforge.ir.partition import partition_mixed_ir
    from amsforge.runtime.cross_events import CrossBinding
    parts=partition_mixed_ir(prepared.module)
    runtime={**pack(prepared.runtime),'until_tick':format(job.until_tick,'x'),
        'settle_d2a_before_a2d':prepared.resolved.settle_d2a_before_a2d,'required_capabilities':requirements,
        'a2d':pack(parts.a2d),'d2a':pack(parts.d2a),'sampled_real':pack(parts.sampled_real),
        'cross':pack(tuple(CrossBinding(c.id,c.body_id,c.direction,c.span) for c in prepared.module.cross_events))}
    seed={'manifest':strict_json(prepared.manifest_seed),'job':{
        'top':job.project.top,'manifest_path':str(job.project.manifest_path),'output':str(job.output),
        'sources':source_paths,'measurement_request':strict_json(request_bytes(job.measurement_request)) if job.measurement_request else None}}
    payloads={'module_ir':render_ir_json(prepared.module).encode(),'event_ir':render_ir_json(prepared.event_module).encode(),
        'physical_program':canonical_json(program),'source_spans':canonical_json([asdict(s) for s in prepared.source_spans]),
        'resolved_bridges':canonical_json(pack(prepared.resolved)),'backend':canonical_json(pack(prepared.backend)),
        'runtime':canonical_json(runtime),'manifest_seed':canonical_json(seed),
        'artifacts':canonical_json({name:'artifacts/'+name for name,_ in prepared.artifacts}),
        'observations':canonical_json(pack(prepared.observations))}
    if prepared.recording is not None:payloads['recording']=canonical_json(pack(prepared.recording))
    for name,content in payloads.items():refs[name]=store('prepared/'+name+'.json',content)
    refs.setdefault('recording',None)
    descriptor=PreparedDescriptor(nonce,tuple(sorted(assets.items())),PreparedReferences(**refs))
    path=directory/'prepared.json';path.write_bytes(descriptor_bytes(descriptor))
    return path


def _open_root(root):
    fd=os.open('/',os.O_RDONLY|os.O_DIRECTORY)
    try:
        for piece in root.absolute().parts[1:]:
            if piece in ('','.','..'):raise ValueError('unsafe prepared directory path')
            child=os.open(piece,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd)
            os.close(fd);fd=child
        return fd
    except BaseException:
        os.close(fd);raise


def _read_assets(descriptor):
    from .codec import MAX_DESCRIPTOR_BYTES
    root_fd=None
    try:
        root_fd=_open_root(descriptor.parent)
        leaf=os.open(descriptor.name,os.O_RDONLY|os.O_NOFOLLOW,dir_fd=root_fd)
        with os.fdopen(leaf,'rb') as stream:
            info=os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode):raise ValueError('unsupported prepared descriptor')
            if info.st_size>MAX_DESCRIPTOR_BYTES:raise ValueError('prepared descriptor exceeds 16 MiB')
            descriptor_content=stream.read(MAX_DESCRIPTOR_BYTES+1)
            parsed=parse_descriptor(descriptor_content)
            descriptor_digest=hashlib.sha256(descriptor_content).hexdigest()
        expected={name for name,_ in parsed.assets}|{descriptor.name};actual=set()
        def inventory(fd,prefix=''):
            for name in os.listdir(fd):
                relative=prefix+name
                mode=os.stat(name,dir_fd=fd,follow_symlinks=False).st_mode
                if stat.S_ISDIR(mode):
                    child=os.open(name,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd)
                    try:inventory(child,relative+'/')
                    finally:os.close(child)
                elif stat.S_ISREG(mode):actual.add(relative)
                else:raise ValueError('prepared bundle contains symlink or unsupported file')
        inventory(root_fd)
        if actual!=expected:raise ValueError('prepared asset inventory mismatch')
        contents={}
        for name,meta in parsed.assets:
            fd=os.dup(root_fd)
            try:
                pieces=name.split('/')
                for piece in pieces[:-1]:
                    child=os.open(piece,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd)
                    os.close(fd);fd=child
                leaf=os.open(pieces[-1],os.O_RDONLY|os.O_NOFOLLOW,dir_fd=fd)
                with os.fdopen(leaf,'rb') as stream:
                    info=os.fstat(stream.fileno())
                    if not stat.S_ISREG(info.st_mode) or info.st_size!=meta.size:
                        raise ValueError('unsupported prepared asset or size mismatch')
                    content=bytearray();digest=hashlib.sha256()
                    while True:
                        chunk=stream.read(1024*1024)
                        if not chunk:break
                        content.extend(chunk);digest.update(chunk)
                        if len(content)>meta.size:raise ValueError('prepared asset grew during reading')
                if len(content)!=meta.size or digest.hexdigest()!=meta.sha256:
                    raise ValueError('prepared asset digest/size mismatch')
                contents[name]=bytes(content)
            finally:os.close(fd)
        return parsed,contents,descriptor_digest
    except OSError as exc:raise ValueError('unsafe or missing prepared asset') from exc
    finally:
        if root_fd is not None:os.close(root_fd)


def read_prepared_bundle(descriptor, *, with_digest=False):
    from amsforge.project import CapturedSource,ProjectInput
    from amsforge.project_job_protocol import CapturedProjectJob
    from amsforge.performance.codec import parse_request
    from amsforge.probes.recording.model import RequestedGrid
    parsed,contents,descriptor_digest=_read_assets(Path(descriptor));refs=parsed.prepared;meta=dict(parsed.assets)
    def payload(name):
        value=strict_json(contents[getattr(refs,name)])
        expected=list if name=='source_spans' else dict
        if type(value) is not expected:raise ValueError('invalid prepared '+name+' payload type')
        return value
    module=parse_ir_json(contents[refs.module_ir].decode());event=parse_ir_json(contents[refs.event_ir].decode())
    seed=payload('manifest_seed')
    if set(seed)!={'manifest','job'}:raise ValueError('invalid prepared seed fields')
    jobmeta=seed['job']
    if type(jobmeta) is not dict:raise ValueError('invalid prepared job metadata type')
    if set(jobmeta)!={'top','manifest_path','output','sources','measurement_request'}:raise ValueError('invalid prepared job metadata')
    roles={asset.role:path for path,asset in parsed.assets if asset.role not in ('source','prepared')}
    def raw(role):return contents[roles[role]] if role in roles else None
    def original(role):
        value=meta[roles[role]].resolved_path if role in roles else None
        return Path(value) if value is not None else None
    sources=[]
    project_data=strict_json(raw('project'))
    if type(jobmeta['sources']) is not list or len(jobmeta['sources'])!=len(project_data['sources']):
        raise ValueError('prepared source inventory differs')
    for path,logical in zip(jobmeta['sources'],project_data['sources']):
        if type(path) is not str or path not in meta or meta[path].role!='source' or meta[path].logical_path!=logical:
            raise ValueError('prepared source identity differs')
        sources.append(CapturedSource(Path(meta[path].resolved_path),contents[path],meta[path].sha256))
    if len(set(s.path for s in sources))!=len(sources) or len(sources)!=sum(a.role=='source' for a in meta.values()):
        raise ValueError('ambiguous prepared source inventory')
    manifest_path=original('project')
    if str(manifest_path)!=jobmeta['manifest_path'] or project_data['top']!=jobmeta['top']:
        raise ValueError('prepared project identity differs')
    if any(not s.path.is_relative_to(manifest_path.parent) for s in sources):raise ValueError('prepared source path escape')
    project=ProjectInput(jobmeta['top'],tuple(sources),manifest_path,_sha(raw('project')),raw('project'))
    runtime_raw=payload('runtime')
    policy_names={'tick_period_seconds','until_seconds','event_time_tolerance_seconds','max_same_time_iterations','max_events_per_time'}
    if set(runtime_raw)!=policy_names|{'until_tick','settle_d2a_before_a2d','required_capabilities','a2d','d2a','sampled_real','cross'}:
        raise ValueError('invalid prepared runtime fields')
    require_capabilities(runtime_raw['required_capabilities'],supported=_CAPABILITIES)
    runtime=CosimConfig(**{k:unpack(v,k) for k,v in runtime_raw.items() if k in policy_names})
    from amsforge.runtime.rust_core.physical_adapter import _integer
    until=_integer(runtime_raw['until_tick'])
    measurement=parse_request(jobmeta['measurement_request']) if jobmeta['measurement_request'] is not None else None
    output=Path(jobmeta['output'])
    if not output.is_absolute() or '..' in output.parts:raise ValueError('invalid prepared output identity')
    job=CapturedProjectJob(project,raw('bridges'),raw('deck'),raw('policy'),raw('solver'),until,output,parsed.nonce,
        original('bridges'),original('deck'),original('policy'),original('solver'),raw('probe-plan'),raw('recording-policy'),
        original('probe-plan'),original('recording-policy'),measurement,'python')
    resolved=bridges_from_data(payload('resolved_bridges'));backend=backend_from_data(payload('backend'))
    if resolved.module!=module.name or resolved.bridges!=module.bridges:raise ValueError('prepared resolved bridges differ from IR')
    from amsforge.bridges.config import parse_bridge_config
    original_config=parse_bridge_config(job.config_bytes.decode(),str(job.config_path or '<captured-bridges>'))
    if resolved!=replace(original_config,bridges=module.bridges):raise ValueError('prepared configuration differs from captured input')
    expected_runtime=CosimConfig(resolved.tick_period_seconds,resolved.tick_period_seconds*until,
        resolved.event_time_tolerance_seconds,resolved.max_same_time_iterations,resolved.max_events_per_time)
    if runtime!=expected_runtime or runtime_raw['settle_d2a_before_a2d'] is not resolved.settle_d2a_before_a2d:
        raise ValueError('prepared runtime policy differs from captured input')
    from amsforge.ir.partition import partition_mixed_ir
    from amsforge.runtime.cross_events import CrossBinding
    parts=partition_mixed_ir(module)
    expected_bindings={'a2d':pack(parts.a2d),'d2a':pack(parts.d2a),'sampled_real':pack(parts.sampled_real),
        'cross':pack(tuple(CrossBinding(c.id,c.body_id,c.direction,c.span) for c in module.cross_events))}
    if event!=parts.event or any(runtime_raw[k]!=v for k,v in expected_bindings.items()):
        raise ValueError('prepared event partition or bindings differ from IR')
    if runtime.tick_period_seconds*until!=runtime.until_seconds:raise ValueError('prepared horizon differs')
    if runtime.tick_period_seconds!=resolved.tick_period_seconds:raise ValueError('prepared tick period differs')
    spans=tuple(_span_from_data(s) for s in payload('source_spans'))
    program=payload('physical_program')
    if set(program)!={'schema_version','status','program','diagnostics'} or program['schema_version']!='1.0':
        raise ValueError('invalid physical eligibility envelope')
    if program['status']=='supported':
        if program['diagnostics'] or type(program['program']) is not dict or program['program'].get('spans')!=len(spans):
            raise ValueError('invalid supported physical program')
        lowered=LoweredProgram(canonical_json(program['program']).rstrip(b'\n'),spans);diagnostics=()
    elif program['status']=='unsupported':
        if program['program'] is not None or not program['diagnostics']:raise ValueError('invalid unsupported physical program')
        lowered=None
        diagnostics=tuple(PreparedDiagnostic(v['category'],v['message'],_span_from_data(v['span'])) for v in program['diagnostics'])
    else:raise ValueError('unknown physical eligibility status')
    recording=recording_from_data(payload('recording')) if refs.recording is not None else None
    observation_data=unpack(payload('observations'))
    if type(observation_data['observation_times']) is dict:
        observation_data['observation_times']=construct(RequestedGrid,observation_data['observation_times'])
    observations=construct(ObservationSpec,observation_data)
    expected_requirements={'mixed-v1'}
    for active,name in [(bool(module.cross_events),'source-cross-v1'),(recording is not None,'recording-v1'),
        (resolved.cdr_observations,'cdr-v1'),(job.solver_profile_bytes is not None,'solver-v1'),
        (bool(parts.sampled_real),'sampled-real-v1')]:
        if active:expected_requirements.add(name)
    if set(runtime_raw['required_capabilities'])!=expected_requirements:
        raise ValueError('prepared capabilities do not match actual requirements')
    artifact_map=payload('artifacts')
    static_names={'model.ir.json','model.va','model.cir','origin-map.json','bridges.json'}
    if type(artifact_map) is not dict or not static_names<=set(artifact_map):
        raise ValueError('missing prepared lowering artifacts')
    if any(name not in static_names and not name.startswith('inputs/') for name in artifact_map):
        raise ValueError('runtime output cannot be supplied as a prepared artifact')
    artifacts=[]
    for name,path in artifact_map.items():
        safe_asset_path(name)
        if path not in meta or meta[path].role!='prepared':raise ValueError('invalid prepared artifact reference')
        artifacts.append((name,contents[path]))
    execution=PreparedMixedExecution(job,module,event,resolved,lowered,diagnostics,spans,backend,runtime,recording,
        canonical_json(seed['manifest']),tuple(sorted(artifacts)),observations)
    return (execution,descriptor_digest) if with_digest else execution
