# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Production worker and CLI invocations, with independent observed identity checks."""
from dataclasses import replace
import os
from pathlib import Path
from amsforge.project_job_supervisor import WorkerOutcome
from amsforge.project_job_protocol import read_job_bundle
from amsforge.prepared_mixed.prepare import read_prepared_bundle
from . import controls
from .storage import digest, file_digest, read_json, inventory
from .oracles import require

BACKENDS={'P':'python','H':'rust-hybrid','N':'rust-native'}
MEMORY_WRAPPER='''import json,os,resource,runpy,sys
from pathlib import Path
memory=Path(sys.argv[1])
sys.argv=['amsforge',*sys.argv[2:]]
try:
    runpy.run_module('amsforge',run_name='__main__')
finally:
    with memory.open('x') as stream:
        json.dump({'parent_python_peak_rss_bytes':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024},stream)
        stream.write('\\n'); stream.flush(); os.fsync(stream.fileno())
'''


def control_environment(environment, control):
    controls.verify(control)
    return dict(environment,PYTHONPATH=str(Path(control['package']).parent),PYTHONSAFEPATH='1',OMP_NUM_THREADS='1')


def build(trial: dict, frozen: dict, directory: Path, *, supervisor_fd: int | None) -> tuple[list[str],dict]:
    case=frozen['capture']['cases'][trial['case_index']]
    execution=frozen['execution']; arm=trial['arm']; worker=trial['boundary']=='worker'
    result=Path(directory)/'result'; terminal=Path(directory)/'terminal.json'
    env=dict(execution['environment'],OMP_NUM_THREADS='1',PYTHONSAFEPATH='1')
    python=execution['python']
    if worker and (type(supervisor_fd) is not int or supervisor_fd<0): raise ValueError('worker requires supervisor descriptor')
    if arm.startswith('shipping'):
        env=control_environment(env,frozen['capture']['controls'][arm])
        if worker:
            job=read_job_bundle(Path(case['raw_bundle']))
            require(job.event_engine=='python' and job.measurement_request is None,'shipping control is not ordinary Python')
            return [python,'-B','-P','-m','amsforge.project_job_worker',case['raw_bundle'],str(result),str(terminal),str(supervisor_fd)],env
    elif arm not in BACKENDS: raise ValueError('unknown comparison arm')
    if worker:
        argv=([execution['native_worker'],'run'] if arm=='N' else [python,'-B','-P','-m','amsforge.prepared_mixed.python_worker'])
        argv+=['--bundle',case['prepared_bundle'],'--result',str(result),'--record',str(terminal),'--supervisor-fd',str(supervisor_fd)]
        if arm!='N': argv+=['--backend',BACKENDS[arm]]
        return argv,env
    args=list(case['cli_args'])
    require(args and args[0]=='simulate' and not any(a.split('=',1)[0] in ('--output-dir','--event-engine','--cosim-backend') for a in args),'unexpected selector in captured CLI')
    args+=['--output-dir',str(result)]
    args+=['--event-engine','python'] if arm.startswith('shipping') else ['--cosim-backend',BACKENDS[arm]]
    if case['rss_cap_bytes'] is not None:
        return [python,'-B','-P','-c',MEMORY_WRAPPER,str(Path(directory)/'parent-memory.json'),*args],env
    return [python,'-B','-P','-m','amsforge',*args],env


def _outcome(measured, deadline):
    rss=measured.get('metrics',{}).get('sampled_tree_rss_bytes',{})
    if hasattr(rss,'value'): rss=rss.value
    elif isinstance(rss,dict): rss=rss.get('value',0)
    return WorkerOutcome(exit_code=measured.get('exit_code'),deadline_expired=measured.get('timed_out',True),
        descendants_reaped=measured.get('cleanup_verified',False),descendant_failure=measured.get('descendant_failure',True),
        cancelled=measured.get('cancelled',True),deadline_monotonic=deadline,wall_seconds=measured.get('wall_seconds',0),
        parent_peak_rss_bytes=0,worker_peak_rss_bytes=rss or 0,descendants_peak_rss_bytes=0,combined_peak_rss_bytes=rss or 0,
        parent_peak_cpu_seconds=0,worker_peak_cpu_seconds=0,combined_peak_cpu_seconds=0)


def _inputs(manifest,job):
    import hashlib
    sha=lambda value: hashlib.sha256(value).hexdigest() if value is not None else None
    expected=dict(status='completed',until_tick=job.until_tick,project_path=str(job.project.manifest_path),project_sha256=job.project.manifest_sha256,
        sources=[dict(path=str(src.path),sha256=src.sha256) for src in job.project.sources],bridges_sha256=sha(job.config_bytes),
        testbench_sha256=sha(job.deck_bytes),numerical_policy_sha256=sha(job.policy_bytes))
    require(all(manifest.get(k)==v for k,v in expected.items()),'observed input identity differs')
    if job.solver_profile_bytes is not None:
        # Product validation binds actual solver readback; retain its full saved block.
        require(manifest.get('ngspice_solver') is not None,'missing solver profile evidence')


def validate_output(trial: dict, frozen: dict, directory: Path, measured: dict, *, deadline: float) -> dict:
    from amsforge.project_job_publish import validate_worker_result, _validate_native_identity
    from amsforge.runtime.rust_core.native_worker import NativeWorkerIdentity
    case=frozen['capture']['cases'][trial['case_index']]; arm=trial['arm']
    result=Path(directory)/'result'; manifest=read_json(result/'manifest.json')
    raw=read_job_bundle(Path(case['raw_bundle']))
    _inputs(manifest,raw)
    validate_tools(manifest,arm,frozen['execution'],result)
    expected_engine='rust' if arm in ('H','N') else 'python'
    validate_engine(manifest,arm,frozen['execution']['build'])
    kwargs={}; observed={}
    if arm in BACKENDS:
        backend=BACKENDS[arm]; block=manifest.get('cosim_backend',{})
        require(block.get('kind')==backend and block.get('schema_version')=='1.0','observed backend differs')
        build=frozen['execution']['build']
        if arm=='N':
            selected=NativeWorkerIdentity(Path(frozen['execution']['native_worker']),build['native_engine'],build['native_build'])
            kwargs['native_identity']=selected
            _validate_native_identity(manifest,result,inventory(result),selected,block.get('prepared_bundle_sha256'))
            observed=dict(engine=build['native_engine'],build=build['native_build'],backend=block)
        else:
            selected=build['prepared'][backend]
            require(read_json(result/'prepared-worker-identity.json')==selected,'observed prepared build differs')
            kwargs.update(cosim_backend_kind=backend,prepared_build_identity=selected)
            if arm=='H':
                require(manifest.get('event_engine')==build['hybrid_engine'],'observed hybrid extension differs')
            observed=dict(build=selected,backend=block)
        if trial['boundary']=='worker': kwargs['prepared_bundle_sha256']=file_digest(Path(case['prepared_bundle']))
    if trial['boundary']=='worker':
        job=raw if arm.startswith('shipping') else read_prepared_bundle(Path(case['prepared_bundle'])).job
        job=replace(job,event_engine=expected_engine)
        validate_worker_result(job,_outcome(measured,deadline),result,Path(directory)/'terminal.json',**kwargs)
    else:
        from amsforge.project_job_publish import _validate_conditional_evidence
        from amsforge.probes.recording.project import validate_recording_result
        actual=inventory(result)
        _validate_conditional_evidence(replace(raw,event_engine=expected_engine),manifest,result,actual)
        validate_recording_result(raw,manifest,result,actual)
        supervision=manifest.get('execution_supervision',{})
        require(supervision.get('mode')=='process-group-worker' and supervision.get('descendants_reaped') is True,'missing safe CLI supervision')
        require(supervision.get('deadline_seconds')==case['production_seconds'],'production CLI deadline differs')
        if case['rss_cap_bytes'] is not None:
            cap=case['rss_cap_bytes']
            for name in ('parent_peak_rss_bytes','combined_peak_rss_bytes'):
                value=supervision.get(name)
                require(type(value) is int and 0<value<=cap,'production RSS cap exceeded')
            value=read_json(Path(directory)/'parent-memory.json').get('parent_python_peak_rss_bytes')
            require(type(value) is int and 0<value<=cap,'parent HWM cap exceeded')
    return dict(observed=observed,manifest_sha256=file_digest(result/'manifest.json'))


def validate_engine(manifest, arm, build):
    if arm in ('H','N'):
        expected=build['hybrid_engine' if arm=='H' else 'native_engine']
        require(manifest.get('event_engine')==expected,'observed event engine identity differs')
    else:
        require('event_engine' not in manifest,'unexpected Rust event engine evidence')


def validate_tools(manifest, arm, execution, result):
    tools=execution['tools']
    expected=tools['ngspice']
    require(manifest.get('ngspice_shared_library_sha256')==expected['sha256']
            and manifest.get('ngspice_shared_library')==expected['path'],'observed ngspice differs from frozen tool')
    if arm=='N':
        linked=read_json(Path(result)/'native-build-identity.json').get('linked_zlib',{})
        require(linked.get('library_path')==tools['zlib']['path'] and linked.get('library_sha256')==tools['zlib']['sha256'],
                'observed zlib differs from frozen tool')
    if arm=='H':
        require(manifest.get('event_engine',{}).get('extension_sha256')==tools['extension']['sha256'],
                'observed extension differs from frozen tool')
