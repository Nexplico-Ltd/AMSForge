# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Run complete engine matrices sequentially and retain exact execution evidence."""
import argparse
from datetime import datetime,timezone
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parents[2]


def _capture(argv):
    return subprocess.check_output(argv,cwd=ROOT,text=True).strip()


def _launch(argv,log):
    from tests.integration.container_execution import run_container
    result=run_container(argv,timeout=43200)
    log.write_text(result.stdout+result.stderr,encoding='utf-8')
    return result.returncode


def _write(path,data):path.write_text(json.dumps(data,indent=2,sort_keys=True)+'\n',encoding='utf-8')


def prepare(launcher:str,image:str,evidence_root:Path,*,config:Path|None=None)->dict:
    if launcher not in ('docker','podman'):raise ValueError('Unsupported launcher.')
    evidence_root=Path(evidence_root).absolute()
    if evidence_root.exists() or evidence_root.is_symlink() or not evidence_root.parent.is_dir():raise ValueError('New evidence directory with existing parent required.')
    revision=_capture(['git','-C',str(ROOT),'rev-parse','HEAD'])
    if _capture(['git','-C',str(ROOT),'status','--porcelain']):raise ValueError('Qualification requires a clean committed source tree.')
    identity=_capture([launcher,'image','inspect','--format','{{.Id}}',image])
    if len(identity)==64 and all(c in '0123456789abcdef' for c in identity):identity='sha256:'+identity
    if not identity.startswith('sha256:') or len(identity)!=71:raise ValueError('Actual inspected image identity required.')
    raw=json.loads(_capture([launcher,'image','inspect','--format','{{json .Config.Env}}',image]))
    selected=dict(v.split('=',1) for v in raw if v.startswith(('AMSFORGE_REVISION=','AMSFORGE_SOURCE_DIRTY_STATE=')))
    if selected.get('AMSFORGE_REVISION')!=revision or selected.get('AMSFORGE_SOURCE_DIRTY_STATE')!='clean':raise ValueError('Installed image source identity does not match clean checkout.')
    user=[]
    if launcher=='podman':
        rootless=_capture([launcher,'info','--format','{{.Host.Security.Rootless}}']).lower()
        if rootless not in ('true','false'):raise ValueError('Podman user namespace identity unavailable.')
        user=['--user','0:0' if rootless=='true' else f'{os.getuid()}:{os.getgid()}']
    selected_config=(ROOT/'scripts/performance/baseline.json') if config is None else (ROOT/config if not Path(config).is_absolute() else Path(config))
    if selected_config.is_symlink():raise ValueError('Repository configuration file required.')
    selected_config=selected_config.resolve()
    if not selected_config.is_relative_to(ROOT.resolve()) or not selected_config.is_file():raise ValueError('Repository configuration file required.')
    from amsforge.performance.codec import parse_config
    content=selected_config.read_bytes();parse_config(content)
    config_path=selected_config.relative_to(ROOT.resolve()).as_posix()
    evidence_root.mkdir()
    (evidence_root/'configuration.json').write_bytes(content)
    data=dict(launcher=launcher,image=image,image_identity=identity,revision=revision,source_root=str(ROOT),user_args=user,evidence_root=str(evidence_root),
              config_path=config_path,config_sha256=hashlib.sha256(content).hexdigest())
    _write(evidence_root/'environment.json',data)
    return data


def _cleanup(launcher,label):
    command=[launcher,'ps','--all','--filter','label='+label,'--format','{{.ID}}']
    ids=_capture(command).splitlines()
    for identifier in ids:
        if not identifier or any(c not in '0123456789abcdef' for c in identifier):raise ValueError('Invalid owned container identity.')
        subprocess.run([launcher,'stop','--time','5',identifier],capture_output=True,check=False)
        subprocess.run([launcher,'rm','--force',identifier],capture_output=True,check=False)
    if _capture(command):raise RuntimeError('Owned qualification container cleanup is unconfirmed.')
    return dict(status='complete',observed_container_ids=ids)


def hash_evidence(root:Path)->dict:
    root=Path(root);result={}
    for path in sorted(root.rglob('*')):
        if path.is_symlink():raise ValueError('Evidence cannot contain symlinks.')
        if path.is_file() and path!=root/'sha256.json':
            with path.open('rb') as stream:result[path.relative_to(root).as_posix()]=hashlib.file_digest(stream,'sha256').hexdigest()
    return result


def check_hashes(root:Path,manifest:dict)->None:
    if hash_evidence(root)!=manifest:raise ValueError('Qualification evidence hash or inventory mismatch.')


def run_matrices(prepared:dict)->dict:
    root=Path(prepared['evidence_root']);launcher=prepared['launcher'];executions=[]
    for role,policy in (('control','python'),('candidate','rust')):
        if hashlib.sha256((ROOT/prepared['config_path']).read_bytes()).hexdigest()!=prepared['config_sha256']:
            raise ValueError('Qualification configuration changed after preparation.')
        directory=root/role;directory.mkdir()
        label='amsforge.rust.owner='+secrets.token_hex(16)
        argv=[launcher,'run','--rm','--network','none','--read-only','--tmpfs','/tmp:rw,nosuid,size=256m',
              *prepared['user_args'],'--label',label,'--volume',f'{ROOT}:/workspace:ro','--volume',f'{directory}:/artifacts',
              '--entrypoint','env',prepared['image'],f'AMSFORGE_BENCHMARK_LAUNCHER={launcher}',
              f'AMSFORGE_BENCHMARK_IMAGE_ID={prepared["image_identity"]}','OMP_NUM_THREADS=1','OPENBLAS_NUM_THREADS=1',
              '/opt/amsforge/venv/bin/python','-m','scripts.performance.runner','--config',prepared['config_path'],
              '--event-engine',policy,'--output-dir','/artifacts/baseline']
        row=dict(role=role,policy=policy,argv=argv,started_at=datetime.now(timezone.utc).isoformat(),exit_code=None,owner_label=label)
        started=time.monotonic();interrupted=False
        try:row['exit_code']=_launch(argv,directory/'process.log')
        except KeyboardInterrupt:
            interrupted=True;row.update(exit_code=130,diagnostic='cancelled')
        except Exception as error:row.update(exit_code=125,diagnostic=str(error))
        finally:
            row.update(finished_at=datetime.now(timezone.utc).isoformat(),elapsed_seconds=time.monotonic()-started)
            try:row['cleanup']=_cleanup(launcher,label)
            except Exception as error:row.update(cleanup=dict(status='unconfirmed',diagnostic=str(error)),exit_code=125)
            executions.append(row);_write(directory/'execution.json',row)
        print(f'{launcher}/{role}: exit {row["exit_code"]}',flush=True)
        if interrupted or row['cleanup']['status']!='complete':break
    report={**prepared,'schema_version':'1.0','status':'executed' if len(executions)==2 and all(r['exit_code']==0 for r in executions) else 'failed','executions':executions}
    _write(root/'execution.json',report)
    manifest=hash_evidence(root);_write(root/'sha256.json',manifest);check_hashes(root,manifest)
    return report


def run_qualification(launcher:str,image:str,evidence_root:Path,*,config:Path|None=None)->dict:
    return run_matrices(prepare(launcher,image,evidence_root,config=config))


def main(argv=None)->int:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--launcher',choices=('docker','podman'),required=True)
    parser.add_argument('--image',required=True)
    parser.add_argument('--evidence-root',type=Path,required=True)
    parser.add_argument('--config',type=Path)
    args=parser.parse_args(argv)
    try:return 0 if run_qualification(args.launcher,args.image,args.evidence_root,config=args.config)['status']=='executed' else 1
    except (ValueError,OSError,subprocess.SubprocessError) as error:
        print('Rust qualification: '+str(error),file=sys.stderr);return 2


if __name__=='__main__':raise SystemExit(main())
