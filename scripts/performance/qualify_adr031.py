# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Run the frozen ADR-031 qualification executions for one launcher and retain exact evidence."""
import argparse
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import time
from amsforge.performance.codec import dumps,loads,require
from . import env_probe
from . import qualify_rust as q

CONFIG_DIR=Path(__file__).parent
PLAN=(('baseline','baseline-adr031.json'),('event-compat','event-compat-adr031.json'),('regression','regression-adr031.json'))
ENGINE_ARMS=(dict(label='control',pythonpath=None,event_engine='python'),dict(label='candidate',pythonpath=None,event_engine='rust'))
REGRESSION_ARMS=(dict(label='before',pythonpath='/tmp/before',event_engine='python'),dict(label='after',pythonpath='/tmp/current',event_engine='python'))


def _setup_code(wheels:dict,arms_path:str,config:str,output:str)->str:
    install=','.join(f"('{role}','{target}','{wheels[role]}')" for role,target in (('before','/tmp/before'),('after','/tmp/current')))
    return ("import subprocess,sys\n"
            f"for role,target,name in ({install}):\n"
            "    subprocess.run([sys.executable,'-m','pip','install','--no-deps','--no-index','--target',target,'/artifacts/wheels/'+role+'/'+name],check=True)\n"
            f"raise SystemExit(subprocess.run([sys.executable,'-m','scripts.performance.runner','--config',{config!r},'--arms',{arms_path!r},'--output-dir',{output!r}]).returncode)")


def _argv(prepared,label,tail):
    launcher=prepared['launcher']
    return [launcher,'run','--rm','--network','none','--read-only','--tmpfs','/tmp:rw,nosuid,size=256m',
            *prepared['user_args'],'--label',label,'--volume',f'{q.ROOT}:/workspace:ro','--volume',f'{prepared["evidence_root"]}:/artifacts',
            '--entrypoint','env',prepared['image'],f'AMSFORGE_BENCHMARK_LAUNCHER={launcher}',
            f'AMSFORGE_BENCHMARK_IMAGE_ID={prepared["image_identity"]}','OMP_NUM_THREADS=1','OPENBLAS_NUM_THREADS=1',
            '/opt/amsforge/venv/bin/python',*tail]


def run_qualification(launcher:str,image:str,evidence_root:Path,*,freeze:Path,wheels:dict,device:str)->dict:
    freeze=Path(freeze);frozen=loads(freeze.read_bytes())
    require(frozen.get('revision')==q._capture(['git','-C',str(q.ROOT),'rev-parse','HEAD']),'freeze revision equals the clean checkout')
    require(set(wheels)=={'before','after'},'before and after wheels')
    for role,path in wheels.items():
        require(frozen['wheels'][role]['sha256']==hashlib.sha256(Path(path).read_bytes()).hexdigest(),f'frozen {role} wheel')
    prepared=q.prepare(launcher,image,evidence_root,config=CONFIG_DIR/PLAN[0][1])
    root=Path(prepared['evidence_root'])
    shutil.copy2(freeze,root/'freeze.json')
    names={}
    for role,path in wheels.items():
        (root/'wheels'/role).mkdir(parents=True)
        shutil.copy2(path,root/'wheels'/role/Path(path).name);names[role]=Path(path).name
    (root/'probes').mkdir()
    executions=[]
    for name,config in PLAN:
        arms=REGRESSION_ARMS if name=='regression' else ENGINE_ARMS
        (root/f'arms-{name}.json').write_bytes(dumps(dict(schema_version='1.0',arms=list(arms))))
        config_path='scripts/performance/'+config
        require(hashlib.sha256((q.ROOT/config_path).read_bytes()).hexdigest()==hashlib.sha256((CONFIG_DIR/config).read_bytes()).hexdigest(),'frozen configuration')
        arms_path=f'/artifacts/arms-{name}.json';output=f'/artifacts/{name}'
        tail=(['-c',_setup_code(names,arms_path,config_path,output)] if name=='regression'
              else ['-m','scripts.performance.runner','--config',config_path,'--arms',arms_path,'--output-dir',output])
        label='amsforge.adr031.owner='+secrets.token_hex(16)
        argv=_argv(prepared,label,tail)
        row=dict(name=name,config=config_path,argv=argv,started_at=datetime.now(timezone.utc).isoformat(),exit_code=None,owner_label=label)
        (root/'probes'/f'{name}-before.json').write_bytes(dumps(env_probe.snapshot(root,device=device)))
        started=time.monotonic();interrupted=False
        try:row['exit_code']=q._launch(argv,root/f'{name}.log')
        except KeyboardInterrupt:
            interrupted=True;row.update(exit_code=130,diagnostic='cancelled')
        except Exception as error:row.update(exit_code=125,diagnostic=str(error))
        finally:
            row.update(finished_at=datetime.now(timezone.utc).isoformat(),elapsed_seconds=time.monotonic()-started)
            try:row['cleanup']=q._cleanup(launcher,label)
            except Exception as error:row.update(cleanup=dict(status='unconfirmed',diagnostic=str(error)),exit_code=125)
            (root/'probes'/f'{name}-after.json').write_bytes(dumps(env_probe.snapshot(root,device=device)))
            executions.append(row)
        print(f'{launcher}/{name}: exit {row["exit_code"]}',flush=True)
        if interrupted or row['cleanup']['status']!='complete':break
    report={**prepared,'schema_version':'1.0','device':device,'status':'executed' if len(executions)==len(PLAN) and all(r['exit_code']==0 for r in executions) else 'failed','executions':executions}
    q._write(root/'execution.json',report)
    manifest=q.hash_evidence(root);q._write(root/'sha256.json',manifest);q.check_hashes(root,manifest)
    return report


def main(argv=None)->int:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--launcher',choices=('docker','podman'),required=True)
    parser.add_argument('--image',required=True)
    parser.add_argument('--evidence-root',type=Path,required=True)
    parser.add_argument('--freeze',type=Path,required=True)
    parser.add_argument('--wheel-before',type=Path,required=True)
    parser.add_argument('--wheel-after',type=Path,required=True)
    parser.add_argument('--device',required=True)
    args=parser.parse_args(argv)
    try:
        report=run_qualification(args.launcher,args.image,args.evidence_root,freeze=args.freeze,
                                 wheels=dict(before=args.wheel_before,after=args.wheel_after),device=args.device)
        return 0 if report['status']=='executed' else 1
    except (ValueError,OSError,subprocess.SubprocessError,KeyError) as error:
        print('ADR-031 qualification: '+str(error),file=sys.stderr);return 2


if __name__=='__main__':raise SystemExit(main())
