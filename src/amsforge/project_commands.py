# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Project orchestration over deterministic compiler and execution services."""
from dataclasses import replace
from fractions import Fraction
from amsforge.runtime.rust_core.loader import RustEngineError
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import secrets
import sys
import tempfile
import time
from amsforge.performance.collect import measured, current_collector
from amsforge.project import ProjectInput,load_project
from amsforge.elaboration import ElaboratedDesign,elaborate_project
from amsforge.bridges.model import BridgeConfiguration
from amsforge.bridges.config import parse_bridge_config,render_bridge_config
from amsforge.ir.build_project import build_project_ir
from amsforge.ir.codec import render_ir_json
from amsforge.ir.model import IRModule, IRAnalogAssignment
from amsforge.ir.extended_validate import walk_nodes
from amsforge.ir.partition import partition_mixed_ir
from amsforge.ir.extended_validate import domain_views
from amsforge.backends.ngspice.lower import lower_ngspice
from amsforge.backends.ngspice.integral import integral_provenance
from amsforge.backends.ngspice.render import render_veriloga,render_netlist
from amsforge.backends.ngspice.publish import _publish_new_directory
from amsforge.backends.ngspice.mixed_compile import render_mixed_backend,bound_capacitor_state_nodes as _state_nodes,bound_model_observation_nodes
from amsforge.backends.ngspice.mixed_simulate import _compile_openvaf,_library_path,_validate_mixed_deck
from amsforge.backends.ngspice.simulate import SimulationError,_probe_tool_version
from amsforge.backends.ngspice.provenance import build_run_manifest,serialize_run_manifest
from amsforge.backends.ngspice.cosim_config import NgspiceA2DConfig,NgspiceD2AChannel,NgspiceCosimConfig,NgspiceSampledRealChannel
from amsforge.backends.ngspice.cosim_adapter import NgspiceAnalogAdapter
from amsforge.backends.ngspice.source_cross import resolve_bound_source_cross,source_cross_evidence
from amsforge.runtime.cross_events import CrossBinding
from amsforge.backends.ngspice.storage import verify_storage_capability
from amsforge.backends.ngspice.shared import NgspiceLibraryError
from amsforge.runtime.physical_time import CosimConfig,time_record
from amsforge.runtime.cosim import CosimCoordinator
from amsforge.runtime.event_session import EventSession
from amsforge.runtime.event_engine import resolve_event_engine
from amsforge.runtime.mixed_publish import serialize_mixed_artifacts
from functools import partial
from amsforge.runtime.durable_sync import run_concurrently
from amsforge.runtime.trace_sink import TraceSink
from amsforge.project_job_protocol import capture_job, write_job_bundle
from amsforge.project_job_supervisor import supervise_job, WorkerCleanupError
from amsforge.project_job_publish import validate_worker_result, publish_worker_result
from amsforge.project_job_resources import JobResources
from amsforge.probes.inventory import ProbeContext
from amsforge.probes.recording.project import prepare_saved_recording, finish_project_recording
from amsforge.probes.recording.reader import file_digest
from amsforge.probes.recording.recorder import ProbeRecorder
from amsforge.probes.recording.sink import RecordingSink
from amsforge.probes.recording.policy import iter_requested_times


_compile_openvaf = measured('compile')(_compile_openvaf)
validate_worker_result = measured('verify')(validate_worker_result)
publish_worker_result = measured('publish')(publish_worker_result)
serialize_mixed_artifacts = measured('finalize')(serialize_mixed_artifacts)
load_project = measured('input')(load_project)


def analyze_project(input: ProjectInput) -> ElaboratedDesign:
    return elaborate_project(input)


def compile_project(input: ProjectInput,config: BridgeConfiguration | None) -> IRModule:
    return build_project_ir(analyze_project(input),config)


@measured('prepare')
def _prepared(input,config):
    design=analyze_project(input)
    module=build_project_ir(design,config)
    return design,module,replace(config,bridges=module.bridges) if config is not None else None


def _json(value):return json.dumps(value,sort_keys=True,indent=2,allow_nan=False)+'\n'
def _hash(content):return hashlib.sha256(content).hexdigest()


def _revalidate_native_worker(executable,selected,outcome,*,deadline):
    if not (outcome.exit_code==0 and not outcome.deadline_expired and not outcome.cancelled
            and outcome.descendants_reaped and not outcome.descendant_failure
            and time.monotonic()<deadline):
        raise ValueError('worker did not finish safely before deadline')
    from amsforge.runtime.rust_core.native_worker import snapshot_before_deadline
    current=snapshot_before_deadline(executable,deadline)
    if current.engine!=selected.engine or current.build!=selected.build:
        raise ValueError('selected native worker changed during execution')
    return current


def _supervise_native_worker(job,command,private,deadline,reserve):
    if job.measurement_request is None:
        return supervise_job(command,private,deadline,reserve)
    from amsforge.performance.collect import current_collector
    from amsforge.performance.worker import run_measured_worker
    outcomes=[]
    def execute():
        collector=current_collector()
        collector.count('execution')
        with collector.scope('execution'):
            outcomes.append(supervise_job(command,private,deadline,reserve))
        return 0
    run_measured_worker(job.measurement_request,private/'measurement',execute)
    if len(outcomes)!=1:
        raise ValueError('native worker measurement did not produce one supervised outcome')
    return outcomes[0]


def _manifest(input,design,module,*,status,config_bytes=None,deck_bytes=None,policy_bytes=None,backend_metadata=None):
    manifest=build_run_manifest(b'',deck_bytes or b'',{'openvaf':'not run','ngspice':'not run'},os.environ)
    manifest.pop('source_sha256')
    manifest.update(status=status,ir_schema_version=module.schema_version,
      project_path=str(input.manifest_path),project_sha256=input.manifest_sha256,
      sources=[{'path':str(s.path),'sha256':s.sha256} for s in input.sources],
      bridges_sha256=_hash(config_bytes) if config_bytes is not None else None,
      numerical_policy_sha256=_hash(policy_bytes) if policy_bytes is not None else None,
      origins=json.loads(render_ir_json(module))['origins'])
    if deck_bytes is None:manifest.pop('testbench_sha256')
    manifest.update(backend_metadata or {})
    return manifest


@measured('lower')
def _artifacts(design,module,config):
    if module.analog_processes:
        if module.event_processes:
            if config is None:raise ValueError('mixed project backend requires --bridges')
            rendered=render_mixed_backend(module,config)
            analog=partition_mixed_ir(module).analog
        else:
            analog,_=domain_views(module)
            backend=lower_ngspice(analog)
            rendered={'model.ir.json':render_ir_json(module),'model.va':render_veriloga(backend),'model.cir':render_netlist(backend)}
    else:
        analog=None
        rendered={'model.ir.json':render_ir_json(module)}
    if config is not None:rendered['bridges.json']=render_bridge_config(config)
    backend=lower_ngspice(analog) if analog is not None else None
    if backend is not None and backend.integrals:
        original_assignments={node.value.id:node.origin_id for node in walk_nodes(module.analog_processes)
                              if isinstance(node,IRAnalogAssignment) and node.value.kind=='idtmod'}
        backend=replace(backend,integrals=tuple(replace(state,origin_id=original_assignments[state.ir_expr_id])
                                             for state in backend.integrals))
    top_sources={}
    for alias in design.aliases:
        if alias.instance_path==(module.name,):top_sources.setdefault(alias.symbol,alias.original_symbol)
    rendered['origin-map.json']=_json({'origins':json.loads(render_ir_json(module))['origins'],
      **(integral_provenance(backend) if backend is not None else {}),
      'symbols':[{'qualified':'.'.join((*a.instance_path,a.original_symbol)),'symbol':a.symbol} for a in design.aliases],
      'backend_names':dict(backend.names) if backend is not None else {},
      'backend_ports':[{'symbol':symbol,'name':backend.names[symbol],'template_node':f'af_port{i}',
                        'source':top_sources.get(symbol)}
                       for i,symbol in enumerate(analog.ports)] if analog is not None else []})
    return rendered


def _artifact_integral_provenance(rendered):
    origins=json.loads(rendered['origin-map.json'])
    return {key:origins[key] for key in ('analog_integral_strategy','generated_integrals') if key in origins}


def _destination(output):
    if not output.parent.is_dir() or output.exists() or output.is_symlink():
        raise ValueError('output parent must exist and destination must be new')


def publish_project_compile(input,config,output: Path,*,config_bytes=None,policy_bytes=None):
    output=Path(output); _destination(output)
    design,module,resolved=_prepared(input,config)
    if not module.analog_processes:raise ValueError("ngspice backend requires an analog process")
    rendered=_artifacts(design,module,resolved)
    rendered['manifest.json']=_json(_manifest(input,design,module,status='compiled',config_bytes=config_bytes,policy_bytes=policy_bytes,backend_metadata=_artifact_integral_provenance(rendered)))
    stage=Path(tempfile.mkdtemp(prefix=f'.{output.name}.amsforge-',dir=output.parent))
    try:
        for name,content in rendered.items():(stage/name).write_text(content,encoding='utf-8')
        _publish_new_directory(stage,output)
    finally:
        if stage.exists():shutil.rmtree(stage)


def _finish_sinks(trace_sinks,recording_sink):
    """Make every staged stream durable together; later per-sink finish calls are no-ops."""
    sinks=[*trace_sinks,*([recording_sink] if recording_sink is not None else [])]
    run_concurrently([partial(sink.sync,sink.seal()) for sink in sinks])
    for sink in sinks:sink.close_sealed()


def _physical_assignment(record):
    return {**{k:time_record(v) if isinstance(v,Fraction) else v for k,v in record.items() if k!='tick'},
            'time':time_record(record['tick'])}




def _run_project_simulation_in_process(input,config,output: Path,*,until_tick,config_bytes=None,deck_bytes=None,policy_bytes=None,solver_profile_bytes=None,adapter_factory=None,
                                       probe_plan_bytes=None,recording_policy_bytes=None,probe_plan_path=None,recording_policy_path=None,event_engine=None,
                                       prepared: tuple[ElaboratedDesign, IRModule, BridgeConfiguration | None] | None = None,
                                       prepared_execution=None,cosim_backend_kind=None,prepared_bundle_sha256=None):
    output=Path(output); _destination(output)
    if prepared_execution is not None:
        if prepared is not None:raise ValueError('conflicting prepared execution inputs')
        cached=prepared_execution
        if input!=cached.job.project or until_tick!=cached.job.until_tick:
            raise ValueError('prepared execution input identity differs')
        for supplied,captured in ((config_bytes,cached.job.config_bytes),(deck_bytes,cached.job.deck_bytes),
            (policy_bytes,cached.job.policy_bytes),(solver_profile_bytes,cached.job.solver_profile_bytes),
            (probe_plan_bytes,cached.job.probe_plan_bytes),(recording_policy_bytes,cached.job.recording_policy_bytes)):
            if supplied!=captured:raise ValueError('prepared execution captured bytes differ')
        design=None;module=cached.module;resolved=cached.resolved
    else:
        design,module,resolved=_prepared(input,config) if prepared is None else prepared
    if not module.event_processes:
        raise ValueError('project analog-only simulation is not supported; compile the project backend for inspection')
    if module.cross_events and not module.analog_processes:raise ValueError('source cross execution requires proven model_output equations')
    mixed=bool(module.analog_processes or module.cross_events)
    event_engine = resolve_event_engine(event_engine, mixed=mixed)
    if prepared_execution is not None and event_engine=='rust' and prepared_execution.physical_program is None:
        from amsforge.runtime.event_values import EventExecutionError
        diagnostic=prepared_execution.native_diagnostics[0]
        raise EventExecutionError(diagnostic.message,diagnostic.span)
    engine_identity = None
    if mixed and event_engine == 'rust':
        from amsforge.runtime.rust_core.provenance import runtime_identity
        engine_identity = runtime_identity()
    from amsforge.backends.ngspice.solver_profile import parse_solver_profile
    from amsforge.backends.ngspice.runtime_deck import validate_solver_deck
    precision = parse_solver_profile(solver_profile_bytes) if solver_profile_bytes is not None else None
    if precision is not None:
        if not mixed or deck_bytes is None or config is None:
            raise ValueError('solver profile requires a mixed-domain project')
        validate_solver_deck(deck_bytes, precision)
    if mixed and (config is None or deck_bytes is None or until_tick is None):
        raise ValueError('mixed project simulation requires --bridges, --testbench, and --until-tick')
    if not mixed and (config is not None or deck_bytes is not None):
        raise ValueError('event-only project simulation does not accept analog inputs')
    if until_tick is None and any(p.kind=='always' for p in module.event_processes):
        raise ValueError('always processes require --until-tick')
    prepared_recording = prepared_execution.recording if prepared_execution is not None else prepare_saved_recording(ProbeContext(design,module,resolved),
        plan_bytes=probe_plan_bytes,policy_bytes=recording_policy_bytes,deck_bytes=deck_bytes,
        horizon=config.tick_period_seconds*until_tick if mixed else None,
        plan_path=probe_plan_path,policy_path=recording_policy_path)
    stage=Path(tempfile.mkdtemp(prefix=f'.{output.name}.amsforge-',dir=output.parent))
    sinks={}; adapter=None; recording_sink=None; recorder=None; rust_session=None
    try:
        if prepared_recording is not None:
            recording_sink=RecordingSink(stage)
            recorder=ProbeRecorder(prepared_recording,recording_sink)
        if prepared_execution is not None:
            rendered={name:content.decode('utf-8') for name,content in prepared_execution.artifacts}
            for name,content in prepared_execution.artifacts:
                path=stage/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(content)
        else:
            rendered=_artifacts(design,module,resolved)
            for name,content in rendered.items():(stage/name).write_text(content)
        for name in ('events','assignments'):
            sinks[name]=TraceSink(stage,mapper=_physical_assignment if mixed and name=='assignments' else None)
        manifest=json.loads(prepared_execution.manifest_seed) if prepared_execution is not None else _manifest(input,design,module,status='completed',config_bytes=config_bytes,deck_bytes=deck_bytes,policy_bytes=policy_bytes,backend_metadata=_artifact_integral_provenance(rendered))
        if engine_identity is not None:manifest['event_engine']=engine_identity
        if cosim_backend_kind is not None:
            from amsforge.prepared_mixed.identity import build_identity
            identity=build_identity(cosim_backend_kind)
            identity_bytes=_json(identity).encode('utf-8')
            (stage/'prepared-worker-identity.json').write_bytes(identity_bytes)
            manifest['cosim_backend']={'schema_version':'1.0','kind':cosim_backend_kind,
                'prepared_bundle_sha256':prepared_bundle_sha256,'build_identity_sha256':_hash(identity_bytes)}
        if module.cross_events and prepared_execution is None:
            from amsforge.verification.source_cross import capture_source_cross_inputs
            evidence=capture_source_cross_inputs(input,config_bytes,deck_bytes,policy_bytes,solver_profile_bytes)
            for name,content in evidence.items():
                path=stage/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(content)
            manifest['source_cross_input_evidence']={'schema_version':'1.0','artifacts':{name:_hash(content) for name,content in evidence.items()}}
        if mixed and config.cdr_observations and prepared_execution is None:
            from amsforge.cdr_evidence import capture_cdr_inputs
            evidence=capture_cdr_inputs(input,bridge_bytes=config_bytes,deck_bytes=deck_bytes,policy_bytes=policy_bytes,solver_profile_bytes=solver_profile_bytes)
            for name,content in evidence.items():
                path=stage/name
                path.parent.mkdir(parents=True,exist_ok=True)
                path.write_bytes(content)
            manifest['cdr_input_evidence']={'schema_version':'1.0','artifacts':{name:_hash(content) for name,content in evidence.items()}}
        if not mixed:
            if event_engine=='rust':
                from amsforge.runtime.rust_core.adapter import RustEventSession
                from amsforge.runtime.rust_core.provenance import runtime_identity
                session=rust_session=RustEventSession(module,event_sink=sinks['events'],assignment_sink=sinks['assignments'],
                    on_commit=recorder.on_commit if recorder is not None else None,
                    commit_targets=recorder.watched_targets if recorder is not None else None)
                manifest['event_engine']=runtime_identity()
                initial_state=session.initial_state()
            else:
                session=EventSession(module,event_sink=sinks['events'],assignment_sink=sinks['assignments'],
                                     on_commit=recorder.on_commit if recorder is not None else None)
                initial_state=session.state
            if recorder is not None:recorder.record_initial(initial_state,time=0)
            if until_tick is None:
                while session.next_time() is not None:session.run_through(session.next_time())
            else:session.run_through(until_tick)
            (stage/'state.json').write_text(session.state_json() if event_engine=='rust' else session.snapshot().state_json)
            if event_engine=='rust' and runtime_identity()!=manifest['event_engine']:raise ValueError('Rust extension identity changed during execution.')
            manifest['until_tick']=until_tick
        else:
            _validate_mixed_deck(deck_bytes,rendered['model.cir'])
            (stage/'testbench.cir').write_bytes(deck_bytes)
            runtime_deck=stage/'.runtime-input.cir'
            runtime_deck.write_text('\n'.join(line for line in deck_bytes.decode().splitlines() if not re.match(r'(?i)^\s*pre_osdi\b',line))+'\n')
            cross_configs=prepared_execution.backend.cross if prepared_execution is not None else (resolve_bound_source_cross(module,resolved,deck_bytes) if module.cross_events else ())
            compiled=_compile_openvaf(['openvaf','model.va'],cwd=stage,timeout=config.wall_timeout_seconds)
            if compiled.returncode or not (stage/'model.osdi').is_file() or not (stage/'model.osdi').stat().st_size:
                raise SimulationError('openvaf',compiled.stderr or compiled.stdout or 'missing model.osdi')
            library=_library_path()
            try:
                storage_capability=verify_storage_capability(library)
            except NgspiceLibraryError as exc:
                raise SimulationError('ngspice',str(exc)) from exc
            parts=partition_mixed_ir(module)
            if prepared_execution is not None:
                backend=replace(prepared_execution.backend,library_path=library)
                state_nodes=backend.capacitor_state_nodes
            else:
                state_nodes=_state_nodes(module,deck_bytes)
                model_output_nodes,model_input_nodes=bound_model_observation_nodes(module,deck_bytes)
                by_channel={b.channel:b for b in resolved.bridges if b.direction=='a2d'}
                backend=NgspiceCosimConfig(
                  tuple(NgspiceA2DConfig(by_channel[e.channel].id,e.node,by_channel[e.channel].threshold,
                        by_channel[e.channel].hysteresis,by_channel[e.channel].edge_direction,e.observation) for e in config.a2d_endpoints),
                  tuple(NgspiceD2AChannel(e.channel,e.source_name,e.source_kind) for e in config.d2a_endpoints),
                  config.max_step_seconds,config.wall_timeout_seconds,library,
                  tuple(NgspiceSampledRealChannel(e.channel,e.node) for e in config.sampled_real_endpoints),state_nodes,model_output_nodes,model_input_nodes,solver_precision=precision,cross=cross_configs)
            for name in ('synchronization','sampled-voltages','voltages','ngspice-messages'):sinks[name]=TraceSink(stage)
            cross_options={}
            if module.cross_events:
                sinks['source-cross-notifications']=TraceSink(stage)
                cross_options={'cross_sink':sinks['source-cross-notifications']}
            factory=adapter_factory or NgspiceAnalogAdapter
            probe_options={}
            if prepared_recording is not None:
                probe_options['bounded_callbacks']=True
                if prepared_recording.analog_bindings:
                    probe_options.update(on_probe_observation=recorder.on_analog,probe_bindings=prepared_recording.analog_bindings)
            adapter=factory(runtime_deck,backend,model_path=stage/'model.osdi',
              observation_sink=sinks['voltages'],message_sink=sinks['ngspice-messages'],observation_nodes=state_nodes,**cross_options,**probe_options)
            runtime=CosimConfig(config.tick_period_seconds,config.tick_period_seconds*until_tick,
                                config.event_time_tolerance_seconds,config.max_same_time_iterations,config.max_events_per_time)
            observation_options={}
            if config.cdr_observations:
                if module.name!='cdr_top' or runtime.until_seconds!=Fraction(4096,10**9):
                    raise ValueError('CDR observations require cdr_top and the full 4096 UI horizon')
                ui=Fraction(1,10**9)
                origin_map=json.loads(rendered['origin-map.json'])
                aliases={v['qualified']:v['symbol'] for v in origin_map['symbols']}
                control=aliases['cdr_top.control']
                analog=parts.analog
                deck_nodes=[line.split()[1:-1] for line in deck_bytes.decode().splitlines() if line.split() and line.split()[0].casefold()=='n1'][0]
                control_node=deck_nodes[analog.ports.index(control)]
                if control_node not in state_nodes:
                    raise ValueError('CDR Vctrl must have validated derivative-backed state')
                sinks['cdr-grid-raw']=TraceSink(stage)
                observation_options=dict(observation_times=tuple(i*ui for i in range(4097)),
                    on_observation=lambda time:sinks['cdr-grid-raw'].append(dict(time=time_record(time),voltage=adapter.voltage_at(control_node,time))))
            coordinator=CosimCoordinator(parts.event,adapter,runtime,event_engine=event_engine,a2d=parts.a2d,d2a=parts.d2a,sampled_real=parts.sampled_real,cross=tuple(CrossBinding(c.id,c.body_id,c.direction,c.span) for c in module.cross_events),
              event_sink=sinks['events'],assignment_sink=sinks['assignments'],sync_sink=sinks['synchronization'],sample_sink=sinks['sampled-voltages'],settle_d2a_before_a2d=config.settle_d2a_before_a2d,
              on_commit=recorder.on_commit if recorder is not None else None,
              on_bridge_transfer=recorder.on_bridge_transfer if recorder is not None else None,
              requested_observation_times=iter_requested_times(prepared_recording.policy,horizon=runtime.until_seconds) if recorder is not None else None,
              on_requested_observation=adapter.probe_sample_at if prepared_recording is not None and prepared_recording.analog_bindings else (lambda time:None),
              prepared_event_program=prepared_execution.physical_program if prepared_execution is not None and event_engine=='rust' else None,
              **observation_options)
            if event_engine=='rust':rust_session=coordinator.session
            if recorder is not None:recorder.record_initial(coordinator.session.state,time=Fraction(0))
            run=coordinator.run()
            if engine_identity is not None and runtime_identity()!=engine_identity:raise ValueError("Rust extension identity changed during execution.")
            for name,content in serialize_mixed_artifacts(module,run,resolved).items():
                if name not in ('events.ndjson','assignments.ndjson','synchronization.ndjson'):(stage/name).write_bytes(content)
            manifest.update(openvaf=_probe_tool_version('openvaf',stage),ngspice=_probe_tool_version('ngspice',stage),
              bridge_schema_version=config.schema_version,until_tick=until_tick,until_seconds=time_record(runtime.until_seconds),
              tick_period_seconds=time_record(config.tick_period_seconds),event_time_tolerance_seconds=time_record(config.event_time_tolerance_seconds),
              max_step_seconds=time_record(config.max_step_seconds),wall_timeout_seconds=config.wall_timeout_seconds,
              max_same_time_iterations=config.max_same_time_iterations,max_events_per_time=config.max_events_per_time,
              ngspice_shared_library=str(library.resolve()),ngspice_shared_library_sha256=storage_capability['library_sha256'],
              ngspice_storage_capability=storage_capability,
              openmp_num_threads=os.environ.get('OMP_NUM_THREADS','not configured: runtime default'),
              capacitor_state_nodes=list(state_nodes))
            if adapter.discontinuity_capability is not None:
                manifest['ngspice_discontinuity_capability'] = adapter.discontinuity_capability
            if getattr(adapter, 'crossing_refinement_evidence', None) is not None:
                manifest['ngspice_crossing_refinement'] = adapter.crossing_refinement_evidence
            if getattr(adapter, 'thread_policy_evidence', None) is not None:
                manifest['ngspice_thread_policy'] = adapter.thread_policy_evidence
            (stage/'openvaf.stdout').write_text(compiled.stdout);(stage/'openvaf.stderr').write_text(compiled.stderr)
            if precision is not None:
                from amsforge.backends.ngspice.solver_evidence import build_solver_evidence
                block, solver_artifacts = build_solver_evidence(solver_profile_bytes, adapter.runtime_deck_bytes, adapter.solver_readback_bytes)
                if adapter.solver_observed_options != block['observed_options']:
                    raise ValueError('solver audit: adapter observation mismatch')
                for name, content in solver_artifacts.items():
                    path = stage/name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(content)
                manifest['ngspice_solver'] = block
            if module.cross_events:
                paths={b.config_path for b in config.bridges}
                if len(paths)>1:raise ValueError('source cross configuration has inconsistent source paths')
                manifest['source_cross_config_path']=next(iter(paths),None)
                (stage/'source-cross-capability.json').write_bytes(adapter.source_cross_manifest_bytes)
                (stage/'ngspice-runtime.cir').write_bytes(adapter.runtime_deck_bytes)
                manifest['source_cross_events']=source_cross_evidence(module,cross_configs,adapter.source_cross_capability)
                baseline=dict(schema_version='1.0',time=time_record(Fraction(0)),monitors=adapter.source_cross_baseline,
                              states=[dict(symbol=s.symbol,owner_body_id=s.owner_body_id,value=s.initial_value) for s in module.cross_states])
                (stage/'source-cross-baseline.json').write_text(_json(baseline))
            adapter.close();adapter=None;runtime_deck.unlink()
        _finish_sinks(list(sinks.values()),recording_sink)
        for name,sink in sinks.items():os.replace(sink.finish(),stage/(name+'.ndjson'))
        if prepared_recording is not None:
            finish_project_recording(stage,prepared_recording,recording_sink,manifest,
                plan_bytes=probe_plan_bytes,policy_bytes=recording_policy_bytes,
                tick_period=config.tick_period_seconds if mixed else None)
        if mixed and config.cdr_observations:
            from amsforge.cdr_observations import render_cdr_observations
            observed=render_cdr_observations(stage,horizon=runtime.until_seconds,ui=ui,origins=origin_map)
            for name,content in observed.items():(stage/name).write_bytes(content)
            manifest['cdr_observations']={name:_hash(content) for name,content in observed.items()}
            manifest['cdr_observation_ui_seconds']=time_record(ui)
        if module.cross_events:
            block=manifest['source_cross_events']
            for role,name in [('baseline','source-cross-baseline.json'),('notifications','source-cross-notifications.ndjson')]:
                block[role]={'file':name,'sha256':file_digest(stage/name)}
            manifest['source_cross_artifacts']={p.relative_to(stage).as_posix():file_digest(p) for p in sorted(stage.rglob('*')) if p.is_file() and p.name!='manifest.json'}
        (stage/'manifest.json').write_text(serialize_run_manifest(manifest))
        _publish_new_directory(stage,output)
    finally:
        if adapter is not None:adapter.close()
        if rust_session is not None:rust_session.close()
        for sink in sinks.values():sink.abort()
        if recording_sink is not None:recording_sink.abort()
        if stage.exists():shutil.rmtree(stage)


def run_project_simulation(input,config,output: Path,*,until_tick,config_bytes=None,deck_bytes=None,policy_bytes=None,solver_profile_bytes=None,started_monotonic=None,config_path=None,deck_path=None,policy_path=None,solver_profile_path=None,resource_monitor=None,
                           probe_plan_bytes=None,recording_policy_bytes=None,probe_plan_path=None,recording_policy_path=None,event_engine=None,cosim_backend=None):
    """Simulate with Rust event execution and native Rust mixed workers by default."""
    started = time.monotonic() if started_monotonic is None else started_monotonic
    owned_resources = resource_monitor is None and Path("/proc/self/stat").is_file()
    resources = JobResources(started).start() if owned_resources else resource_monitor
    try:
        return _run_project_simulation_supervised(input,config,output,until_tick=until_tick,
            config_bytes=config_bytes,deck_bytes=deck_bytes,policy_bytes=policy_bytes,
            solver_profile_bytes=solver_profile_bytes,started_monotonic=started,
            config_path=config_path,deck_path=deck_path,policy_path=policy_path,
            solver_profile_path=solver_profile_path,resource_monitor=resources,
            probe_plan_bytes=probe_plan_bytes,recording_policy_bytes=recording_policy_bytes,
            probe_plan_path=probe_plan_path,recording_policy_path=recording_policy_path,event_engine=event_engine,
            cosim_backend=cosim_backend)
    finally:
        if owned_resources:
            resources.close()


def _run_project_simulation_supervised(input,config,output: Path,*,until_tick,config_bytes=None,deck_bytes=None,policy_bytes=None,solver_profile_bytes=None,started_monotonic=None,config_path=None,deck_path=None,policy_path=None,solver_profile_path=None,resource_monitor=None,
                                       probe_plan_bytes=None,recording_policy_bytes=None,probe_plan_path=None,recording_policy_path=None,event_engine=None,cosim_backend=None):
    started = time.monotonic() if started_monotonic is None else started_monotonic
    output = Path(output).absolute()
    _destination(output)
    if config_bytes is not None and (cosim_backend is not None or event_engine != 'python'):
        canonical_config_path=str(Path(config_path).resolve()) if config_path is not None else '<captured-bridges>'
        config=parse_bridge_config(config_bytes.decode('utf-8'),canonical_config_path)
    prepared = _prepared(input, config)
    module = prepared[1]
    from amsforge.runtime.cosim_backend import resolve_cosim_backend
    selection=resolve_cosim_backend(cosim_backend,event_engine,mixed=bool(module.analog_processes or module.cross_events))
    event_engine=selection.event_engine
    if module.cross_events and not module.analog_processes:raise ValueError('source cross execution requires proven model_output equations')
    if not module.analog_processes:
        return _run_project_simulation_in_process(input,config,output,until_tick=until_tick,
            config_bytes=config_bytes,deck_bytes=deck_bytes,policy_bytes=policy_bytes,
            solver_profile_bytes=solver_profile_bytes,probe_plan_bytes=probe_plan_bytes,recording_policy_bytes=recording_policy_bytes,
            probe_plan_path=probe_plan_path,recording_policy_path=recording_policy_path,event_engine=event_engine,prepared=prepared)
    if not module.event_processes or config is None or deck_bytes is None or until_tick is None:
        raise ValueError('mixed project simulation requires event and analog processes, --bridges, --testbench, and --until-tick')
    if config_bytes is None:
        raise ValueError('mixed project simulation requires captured bridge bytes')
    deadline = started + config.wall_timeout_seconds
    reserve = min(5.0, config.wall_timeout_seconds * .1)
    if time.monotonic() >= deadline - reserve:
        raise TimeoutError('mixed project input capture exceeded the whole-job budget')
    job = capture_job(input, config_bytes, deck_bytes, policy_bytes,
                      solver_profile_bytes, until_tick, output, secrets.token_hex(16),
                      config_path=Path(config_path).resolve() if config_path is not None else None,
                      deck_path=Path(deck_path).resolve() if deck_path is not None else None,
                      policy_path=Path(policy_path).resolve() if policy_path is not None else None,
                      solver_profile_path=Path(solver_profile_path).resolve() if solver_profile_path is not None else None,
                      probe_plan_bytes=probe_plan_bytes,recording_policy_bytes=recording_policy_bytes,
                      probe_plan_path=Path(probe_plan_path).resolve() if probe_plan_path is not None else None,
                      recording_policy_path=Path(recording_policy_path).resolve() if recording_policy_path is not None else None,
                      measurement_request=current_collector().request if current_collector() is not None else None,event_engine=event_engine)
    native_selected=None
    prepared_build_identity=None
    prepared_worker=cosim_backend is not None or selection.kind == 'rust-native'
    if selection.kind == 'rust-native':
        from amsforge.runtime.rust_core.native_worker import resolve_executable,snapshot_before_deadline,command as native_command
        native_executable=resolve_executable()
        native_selected=snapshot_before_deadline(native_executable,deadline,reserve=reserve)
    elif prepared_worker:
        from amsforge.prepared_mixed.identity import build_identity
        prepared_build_identity=build_identity(selection.kind)
    private = Path(tempfile.mkdtemp(prefix=f'.{output.name}.amsforge-', dir=output.parent)).resolve(strict=True)
    cleanup_verified = True
    try:
        if prepared_worker:
            from amsforge.prepared_mixed.prepare import prepare_mixed,write_prepared_bundle
            prepared_execution=prepare_mixed(job,prepared=prepared)
            descriptor=write_prepared_bundle(private/'bundle',prepared_execution,nonce=job.nonce)
            prepared_digest=_hash(descriptor.read_bytes())
            del prepared_execution
        else:
            descriptor = write_job_bundle(private / 'bundle', job)
        # Workers consume captured files; release the parent's parsed design first.
        del prepared, module
        from amsforge.ir.partition import clear_partition_cache
        clear_partition_cache()  # the cache would otherwise keep the IR alive during the worker run
        result, record = private / 'result', private / 'record.json'
        if selection.kind == 'rust-native':
            command=native_command(native_selected.executable,descriptor,result,record)
        elif prepared_worker:
            command=(sys.executable,'-m','amsforge.prepared_mixed.python_worker','--bundle',str(descriptor),
                '--result',str(result),'--record',str(record),'--supervisor-fd','{supervisor_fd}',
                '--backend',selection.kind)
        else:
            command = (sys.executable, '-m', 'amsforge.project_job_worker', str(descriptor),
                       str(result), str(record), '{supervisor_fd}')
        outcome = (_supervise_native_worker(job,command,private,deadline,reserve)
                   if selection.kind=='rust-native' and job.measurement_request is not None
                   else supervise_job(command, private, deadline, reserve))
        if outcome.exit_code != 0 and not outcome.deadline_expired:
            log = (private / 'worker.log').read_text(encoding='utf-8', errors='replace')
            raise ValueError(f'mixed project worker failed: {log[-4000:].strip()}')
        if native_selected is not None:
            _revalidate_native_worker(native_selected.executable,native_selected,outcome,deadline=deadline)
            validate_worker_result(job,outcome,result,record,native_identity=native_selected,
                                   prepared_bundle_sha256=prepared_digest)
        elif prepared_worker:
            from amsforge.prepared_mixed.identity import build_identity
            if build_identity(selection.kind)!=prepared_build_identity:
                raise ValueError('selected prepared worker code changed during execution')
            validate_worker_result(job,outcome,result,record,prepared_bundle_sha256=prepared_digest,
                                   cosim_backend_kind=selection.kind,
                                   prepared_build_identity=prepared_build_identity)
        else:
            validate_worker_result(job, outcome, result, record)
        manifest_path = result / 'manifest.json'
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        manifest['execution_supervision'] = resource_monitor.evidence(
            outcome, budget=config.wall_timeout_seconds, reserve=reserve)
        manifest_path.write_text(serialize_run_manifest(manifest), encoding='utf-8')
        manifest['execution_supervision'] = resource_monitor.evidence(
            outcome, budget=config.wall_timeout_seconds, reserve=reserve)
        manifest_path.write_text(serialize_run_manifest(manifest), encoding='utf-8')
        if job.measurement_request is not None:
            from amsforge.performance.worker import transfer_worker_measurement
            collector = current_collector()
            if collector is None or collector.directory is None:
                raise ValueError("measurement destination unavailable")
            transfer_worker_measurement(job, private, collector.directory / "worker")
        publish_worker_result(result, output, deadline=deadline)
    except WorkerCleanupError:
        cleanup_verified = False
        raise
    finally:
        if cleanup_verified:
            shutil.rmtree(private)


def _emit_ir(module,output):
    temporary=None
    try:
        with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=output.parent,prefix=f'.{output.name}.amsforge-',delete=False) as stream:
            temporary=Path(stream.name);stream.write(render_ir_json(module));stream.flush();os.fsync(stream.fileno())
        os.link(temporary,output)
    finally:
        if temporary is not None:temporary.unlink(missing_ok=True)


def run_project_command(args):
    resources = None
    try:
        started_monotonic = time.monotonic() if args.command == 'simulate' else None
        if started_monotonic is not None and Path('/proc/self/stat').is_file():
            resources = JobResources(started_monotonic).start()
        input=load_project(Path(args.project))
        config_bytes=Path(args.bridges).read_bytes() if getattr(args,'bridges',None) is not None else None
        config=parse_bridge_config(config_bytes.decode('utf-8'),args.bridges) if config_bytes is not None else None
        policy_bytes=Path(args.numerical_policy).read_bytes() if getattr(args,'numerical_policy',None) is not None else None
        if args.command=='analyze':
            design=analyze_project(input)
            module=build_project_ir(design,config,_analysis_only=True)
            report={'status':'ok','top':input.top,'sources':[{'path':str(s.path),'sha256':s.sha256} for s in input.sources],
                    'origins':len(module.origins),'analog_processes':len(module.analog_processes),'event_processes':len(module.event_processes)}
            sys.stdout.write(_json(report) if args.format=='json' else f"{input.top}: project analysis passed ({len(input.sources)} sources)\n")
        elif args.command=='compile':
            if args.emit_ir is not None:_emit_ir(compile_project(input,config),Path(args.emit_ir))
            else:publish_project_compile(input,config,Path(args.output_dir),config_bytes=config_bytes,policy_bytes=policy_bytes)
        else:
            until=args.until_tick
            if until is not None:
                if not until.isascii() or not until.isdecimal():raise ValueError('--until-tick must be a nonnegative decimal integer')
                until=int(until)
            deck_bytes=Path(args.testbench).read_bytes() if args.testbench is not None else None
            profile_path = getattr(args, 'solver_profile', None)
            profile_bytes = Path(profile_path).read_bytes() if profile_path is not None else None
            probe_path=getattr(args,'probe_plan',None)
            recording_path=getattr(args,'recording_policy',None)
            probe_bytes=Path(probe_path).read_bytes() if probe_path is not None else None
            recording_bytes=Path(recording_path).read_bytes() if recording_path is not None else None
            run_project_simulation(input,config,Path(args.output_dir),until_tick=until,config_bytes=config_bytes,deck_bytes=deck_bytes,policy_bytes=policy_bytes,solver_profile_bytes=profile_bytes,started_monotonic=started_monotonic,config_path=getattr(args,'bridges',None),deck_path=getattr(args,'testbench',None),policy_path=getattr(args,'numerical_policy',None),solver_profile_path=profile_path,resource_monitor=resources,
                probe_plan_bytes=probe_bytes,recording_policy_bytes=recording_bytes,probe_plan_path=probe_path,recording_policy_path=recording_path,event_engine=getattr(args,"event_engine",None),cosim_backend=getattr(args,"cosim_backend",None))
        return 0
    except (OSError,UnicodeError,ValueError,SimulationError,WorkerCleanupError,RustEngineError) as error:
        diagnostic=getattr(error,'diagnostic',None)
        span=diagnostic.span if diagnostic is not None else getattr(error,'span',None)
        message=str(error)
        if span is not None:message=f'{span.path}:{span.start.line}:{span.start.column}: {message}'
        if args.command=='analyze' and args.format=='json':sys.stdout.write(_json({'status':'error','diagnostics':[message]}))
        else:print(f'amsforge project: {message}',file=sys.stderr)
        return 1

    finally:
        if resources is not None:
            resources.close()
