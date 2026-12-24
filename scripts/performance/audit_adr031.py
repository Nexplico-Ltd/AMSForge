# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Independently re-check a finished ADR-031 evidence tree without trusting the driver's own report."""
import argparse
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from amsforge.performance.codec import dumps,decode_trial,loads,parse_config,require
from . import qualify_rust as q
from .qualify_adr031 import PLAN,ENGINE_ARMS,REGRESSION_ARMS


def _check(checks,name,function):
    try:
        detail=function()
        checks[name]=dict(passed=True,detail=detail or 'ok')
    except (ValueError,OSError,KeyError,TypeError,json.JSONDecodeError) as error:
        checks[name]=dict(passed=False,detail=f'{type(error).__name__}: {error}')


def _committed_at(repo,revision):
    result=subprocess.run(['git','-C',str(repo),'show','-s','--format=%cI',revision],capture_output=True,text=True)
    require(result.returncode==0,'freeze revision exists in the repository')
    return datetime.fromisoformat(result.stdout.strip())


def audit(evidence_root:Path,*,repo:Path)->dict:
    root,repo=Path(evidence_root),Path(repo)
    checks={}
    execution=loads((root/'execution.json').read_bytes())
    freeze=loads((root/'freeze.json').read_bytes())

    def inventory():
        q.check_hashes(root,loads((root/'sha256.json').read_bytes()))
    def executions():
        rows=execution['executions']
        require(execution['status']=='executed' and [r['name'] for r in rows]==[n for n,_ in PLAN],'three executions in frozen order')
        for row in rows:require(row['exit_code']==0 and row['cleanup']['status']=='complete',f"{row['name']} exit and cleanup")
    def freezing():
        require(freeze['revision']==execution['revision'],'freeze revision equals the executed revision')
        for role in ('before','after'):
            files=list((root/'wheels'/role).iterdir())
            require(len(files)==1 and hashlib.sha256(files[0].read_bytes()).hexdigest()==freeze['wheels'][role]['sha256'],f'frozen {role} wheel')
        frozen_at=_committed_at(repo,freeze['revision'])
        for row in execution['executions']:
            require(datetime.fromisoformat(row['started_at'])>=frozen_at,f"{row['name']} started after the freeze commit")
    def configuration():
        for row in execution['executions']:
            expected=parse_config((repo/row['config']).read_bytes())
            for tree in _trees(row['name']):
                require(parse_config((tree/'resolved-config.json').read_bytes())==expected,f'{tree.relative_to(root)} frozen configuration')
    def schedule():
        require(not [p for p in root.rglob('.*performance-*')],'no retained private stage')
        for row in execution['executions']:
            config=parse_config((repo/row['config']).read_bytes())
            expected=len(config.scenarios)*(config.warmups+config.repetitions+2)
            for tree in _trees(row['name']):
                summary=loads((tree/'summary.json').read_bytes())
                trials=summary['trials']
                require(len(trials)==expected and len({t['id'] for t in trials})==expected,f'{tree.relative_to(root)} complete unique schedule')
                for embedded in trials:
                    require(embedded['status']=='success' and embedded['exit_code']==0,f"{tree.relative_to(root)}/{embedded['id']} succeeded")
                    shown=decode_trial(dumps({'schema_version':'1.0',**embedded}))
                    original=tree/'trials'/embedded['id']/'trial.json'
                    require(original.is_file() and not original.is_symlink() and decode_trial(original.read_bytes())==shown,f"{tree.relative_to(root)}/{embedded['id']} original trial file")
    def probes():
        for name,_ in PLAN:
            for when in ('before','after'):
                require((root/'probes'/f'{name}-{when}.json').is_file(),f'{name} {when} probe')

    def _trees(name):
        arms=REGRESSION_ARMS if name=='regression' else ENGINE_ARMS
        return [root/name/arm['label'] for arm in arms]

    for name,function in (('inventory',inventory),('executions',executions),('freeze',freezing),('configuration',configuration),('schedule',schedule),('probes',probes)):
        _check(checks,name,function)
    return dict(schema_version='1.0',status='passed' if all(c['passed'] for c in checks.values()) else 'failed',checks=checks)


def main(argv=None)->int:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence-root',type=Path,required=True)
    parser.add_argument('--repo',type=Path,default=Path(__file__).resolve().parents[2])
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args(argv)
    try:
        report=audit(args.evidence_root,repo=args.repo)
        with args.output.open('xb') as stream:stream.write(dumps(report));stream.flush();os.fsync(stream.fileno())
        return 0 if report['status']=='passed' else 1
    except (ValueError,OSError,KeyError) as error:
        print('ADR-031 audit: '+str(error),file=sys.stderr);return 2


if __name__=='__main__':raise SystemExit(main())
