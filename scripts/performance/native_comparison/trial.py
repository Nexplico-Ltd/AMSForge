# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""One supervised invocation, with durable outcomes and post-timing verification."""
from dataclasses import asdict, is_dataclass
import hashlib
import math
import os
from pathlib import Path
import shutil
import time
from scripts.performance import runner
from . import contracts as c, storage as s, freeze, commands, oracles


def finite_copy(value, diagnostics, path='measurement'):
    if is_dataclass(value): value=asdict(value)
    if isinstance(value,dict): return {k:finite_copy(v,diagnostics,path+'.'+str(k)) for k,v in value.items()}
    if isinstance(value,(list,tuple)): return [finite_copy(v,diagnostics,path+'.'+str(i)) for i,v in enumerate(value)]
    if isinstance(value,float) and not math.isfinite(value):
        diagnostics.append(dict(field=path,invalid=repr(value))); return None
    if value is None or type(value) in (str,int,float,bool): return value
    diagnostics.append(dict(field=path,invalid=repr(value))); return None


def metrics(row, measured, case, boundary):
    row['process']={k:v for k,v in measured.items() if k!='metrics'}
    row['resources']=measured.get('metrics',{})
    wall=measured.get('wall_seconds'); rss_metric=row['resources'].get('sampled_tree_rss_bytes',{})
    rss=rss_metric.get('value')
    if type(rss) is int and rss>0: row['peak_rss_bytes']=rss
    if type(wall) in (int,float) and math.isfinite(wall) and wall>0: row['wall_seconds']=wall
    if measured.get('cancelled') is True: return 'cancelled'
    if measured.get('cleanup_verified') is not True or measured.get('descendant_failure') is not False: return 'supervision_failure'
    if measured.get('timed_out') is True: return 'timeout'
    if type(measured.get('exit_code')) is not int or measured['exit_code']!=0: return 'execution_failure'
    limit=case['production_seconds'] if boundary=='worker' else case['cli_seconds']
    valid=(row['wall_seconds'] is not None and row['wall_seconds']<=limit and type(measured.get('resource_samples')) is int
        and measured['resource_samples']>0 and row['peak_rss_bytes'] is not None and rss_metric.get('unit')=='bytes'
        and rss_metric.get('availability') in ('available','partial') and not row['metric_diagnostics'] and c.validate_resources(row['resources']))
    if not valid: return 'metric_failure'
    if case['rss_cap_bytes'] is not None and row['peak_rss_bytes']>case['rss_cap_bytes']: return 'metric_failure'
    return 'success'


def result_snapshot(directory: Path) -> tuple[dict, dict]:
    """Hash result files while counting the same bytes for durable failure records."""
    directory=Path(directory)
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError('result root must be a real directory')
    hashes={}; sizes={}
    for parent,dirs,files in os.walk(directory,followlinks=False):
        for name in dirs+files:
            path=Path(parent)/name
            if path.is_symlink() or not (path.is_dir() or path.is_file()):
                raise ValueError('redirected or special result member: '+str(path))
            if path.is_file():
                digest=hashlib.sha256(); size=0
                with path.open('rb') as stream:
                    while chunk:=stream.read(1024*1024):
                        digest.update(chunk); size+=len(chunk)
                relative=path.relative_to(directory).as_posix()
                hashes[relative]=digest.hexdigest(); sizes[relative]=size
    return dict(sorted(hashes.items())),dict(sorted(sizes.items()))


def evidence_inventory(directory):
    return {k:v for k,v in s.inventory(directory).items()
            if k not in ('trial.json','compact-evidence.json')}


def compact_summary(row: dict) -> dict:
    """Return the complete small trial record persisted before output deletion."""
    return {key:value for key,value in row.items()
            if key not in ('compact_evidence_sha256','evidence_inventory')}


def compact_success(directory: Path, row: dict, case: dict) -> None:
    """Retain a hash-bound validation receipt, then remove bulky validated outputs."""
    directory=Path(directory)
    result=directory/'result'
    if not result.is_dir() or not row['result_inventory']:
        raise ValueError('successful trial has no sealed result tree')
    if set(row['result_sizes'])!=set(row['result_inventory']):
        raise ValueError('successful trial lacks sealed result sizes')
    oracle_files=row['oracle'].get('scientific_files',{})
    if set(oracle_files)!=set(case['scientific_files']) or not set(oracle_files)<=set(row['result_inventory']):
        raise ValueError('scientific oracle inventory is incomplete')
    for name,expected in oracle_files.items():
        actual=(s.digest(s.read_json(result/name)) if Path(name).suffix=='.json'
                else row['result_inventory'][name])
        if actual!=expected:
            raise ValueError('scientific oracle digest differs from sealed output: '+name)
    row['raw_outputs_retained']=False
    receipt=dict(schema_version='1.0',status='validated-and-discarded',
        frozen_sha256=row['frozen_sha256'],trial_id=row['key']['trial_id'],
        result_inventory_sha256=s.digest(row['result_inventory']),result_bytes=row['result_bytes'],
        result_sizes_sha256=s.digest(row['result_sizes']),
        observed_sha256=s.digest(row['observed']),oracle_sha256=s.digest(row['oracle']),
        measurement_sha256=s.file_digest(directory/'measurement.json'),summary=compact_summary(row))
    # The oracle has already checked an isolated copy and the source inventory was
    # rechecked. Only after both checks succeed do we release the large trees.
    s.write_new(directory/'compact-evidence.json',receipt)
    row['compact_evidence_sha256']=s.file_digest(directory/'compact-evidence.json')
    shutil.rmtree(result)
    shutil.rmtree(directory/'verification')


def run_trial(trial: dict, frozen: dict, directory: Path) -> dict:
    c.validate('key',trial)
    directory=Path(directory).absolute(); directory.mkdir(parents=True)
    case=frozen['capture']['cases'][trial['case_index']]
    row=c.record('trial',frozen_sha256=frozen['manifest_sha256'],key=trial,command=[],environment_sha256=None,
        status='identity_failure',process={},resources={},wall_seconds=None,peak_rss_bytes=None,metric_diagnostics=[],
        result_inventory={},result_sizes={},result_bytes=0,raw_outputs_retained=False,compact_evidence_sha256=None,
        evidence_inventory={},observed={},oracle={},error=None)
    pipe=None; phase='identity_failure'; measured={}
    try:
        freeze._validate(frozen); freeze.verify_environment(frozen['execution'])
        for item in frozen['inventories']: s.verify_inventory(Path(item['root']),item['inventory'])
        if trial['boundary']=='worker': pipe=os.pipe()
        argv,env=commands.build(trial,frozen,directory,supervisor_fd=pipe[0] if pipe else None)
        row['command']=argv; row['environment_sha256']=s.digest(env)
        limit=case['production_seconds'] if trial['boundary']=='worker' else case['cli_seconds']
        phase='execution_failure'
        raw=runner.execute(argv,directory,timeout=limit,interval=c.POLICY['sample_interval'],env=env,pass_fds=(pipe[0],) if pipe else ())
        measured=finite_copy(raw,row['metric_diagnostics'])
        s.write_new(directory/'measurement.json',measured)
        row['status']=metrics(row,measured,case,trial['boundary'])
        result=directory/'result'
        if result.exists():
            row['result_inventory'],row['result_sizes']=result_snapshot(result)
            row['result_bytes']=sum(row['result_sizes'].values())
        phase='identity_failure'
        freeze.verify_environment(frozen['execution']); freeze.verify_code(frozen)
        if row['status']=='success':
            phase='validation_failure'
            with oracles.budget(case['validation_seconds']) as deadline:
                row['observed']=commands.validate_output(trial,frozen,directory,raw,deadline=deadline)
            row['oracle']=oracles.verify(case,result,directory/'verification',seconds=case['validation_seconds'])
            s.verify_inventory(result,row['result_inventory'])
            compact_success(directory,row,case)
    except runner.CleanupError as exc:
        if hasattr(exc,'measurement'):
            measured=finite_copy(exc.measurement,row['metric_diagnostics'])
            metrics(row,measured,case,trial['boundary'])
            if not (directory/'measurement.json').exists(): s.write_new(directory/'measurement.json',measured)
        row.update(status='supervision_failure',error=str(exc))
    except KeyboardInterrupt:
        row.update(status='cancelled',error='parent interrupted')
    except Exception as exc:
        row.update(status=phase,error=type(exc).__name__+': '+str(exc))
    finally:
        if pipe:
            for fd in pipe: os.close(fd)
        if not (directory/'measurement.json').exists():
            s.write_new(directory/'measurement.json',dict(error=row['error'],process=measured))
        try:
            if (directory/'result').exists():
                actual,actual_sizes=result_snapshot(directory/'result')
                if row['result_inventory'] and actual!=row['result_inventory']:
                    row.update(status='validation_failure',error='sealed result inventory changed')
                elif not row['result_inventory']:
                    row['result_inventory']=actual
                    row['result_sizes']=actual_sizes
                    row['result_bytes']=sum(actual_sizes.values())
                row['raw_outputs_retained']=True
            row['evidence_inventory']=evidence_inventory(directory)
        except (OSError,ValueError) as exc:
            row.update(status='validation_failure',error='invalid evidence inventory: '+str(exc))
        c.validate('trial',row)
        s.write_new(directory/'trial.json',row)
    return row
