# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Explicit pinned-container development smoke; never an official experiment."""
import argparse
import os
from pathlib import Path
import subprocess
from scripts.performance.native_comparison import contracts as c, storage as s, freeze
from scripts.performance.native_comparison.trial import run_trial

ROOT=Path(__file__).resolve().parents[2]


class MissingPrerequisites(ValueError):
    """A required prebuilt image or prepared environment was not supplied."""


def inside(frozen: Path, output: Path, launcher: str) -> dict:
    value=freeze.load(frozen)
    if value['mode']!='development': raise ValueError('smoke requires a development freeze')
    output=Path(output); output.mkdir(parents=True)
    rows=[]; references={}; failures=[]
    for key in value['schedule']:
        if key['launcher']!=launcher or key['repeat']!=0: continue
        row=run_trial(key,value,output/key['trial_id'])
        summary=dict(key=key,status=row['status']); rows.append(summary)
        if row['status']!='success': failures.append(summary); continue
        ref_arm='shipping-before' if key['arm'].startswith('shipping') else 'P'
        group=(key['case_id'],key['boundary'],ref_arm)
        scientific=row['oracle']['scientific_files']
        if key['arm']==ref_arm: references[group]=scientific
        elif references.get(group)!=scientific: failures.append(dict(key=key,status='scientific_mismatch'))
    report=dict(mode='development',performance_accepted=False,attempts=len(rows),failures=len(failures),failed=failures,rows=rows)
    s.write_new(output/'smoke.json',report)
    return report


def run_smoke(launcher: str, artifacts: Path) -> dict:
    configured=os.environ.get('AMSFORGE_NATIVE_COMPARISON_V2_CONFIG')
    if not configured: raise MissingPrerequisites('AMSFORGE_NATIVE_COMPARISON_V2_CONFIG is required: supply prebuilt images, full development freezes and canonical mounts')
    settings=s.read_json(Path(configured))
    if set(settings)!=set(c.LAUNCHERS) or launcher not in c.LAUNCHERS: raise ValueError('both launcher configurations required')
    config=settings[launcher]
    if set(config)!={'image','frozen','mounts'}: raise ValueError('invalid smoke launcher configuration')
    image=config['image']
    if type(image) is not str or not image.startswith('sha256:') or not s.valid_sha(image[7:]): raise ValueError('immutable image ID required')
    try:
        inspected=subprocess.run([launcher,'image','inspect','--format','{{.Id}}',image],capture_output=True,text=True,check=True,timeout=30).stdout.strip()
    except (OSError,subprocess.SubprocessError) as exc: raise MissingPrerequisites('pinned '+launcher+' image unavailable') from exc
    if launcher=='podman' and s.valid_sha(inspected): inspected='sha256:'+inspected
    if inspected!=image: raise ValueError('actual image identity differs')
    artifacts=Path(artifacts).absolute(); artifacts.mkdir(parents=True)
    argv=[launcher,'run','--rm','--network','none','--user',f'{os.getuid()}:{os.getgid()}']
    if launcher=='podman': argv+=['--userns','keep-id']
    argv+=['--entrypoint','python3','--workdir','/workspace','--env','PYTHONPATH=/workspace/src:/workspace','--env','PYTHONDONTWRITEBYTECODE=1',
           '--volume',str(ROOT)+':/workspace:ro','--volume',str(artifacts)+':/artifacts:rw']
    for mount in config['mounts']:
        if set(mount)!={'source','target'} or not Path(mount['source']).is_absolute() or not Path(mount['target']).is_absolute(): raise ValueError('explicit absolute smoke mounts required')
        if mount['target'] in ('/workspace','/artifacts','/'): raise ValueError('smoke mount overlaps owned root')
        argv+=['--volume',mount['source']+':'+mount['target']+':ro']
    argv += [image,'-B','-m','tests.integration.native_comparison_v2_containers','--inside','--frozen',config['frozen'],'--output','/artifacts/trials','--launcher',launcher]
    with (artifacts/'container.log').open('xb') as log:
        result=subprocess.run(argv,stdout=log,stderr=subprocess.STDOUT,timeout=86400)
    if not (artifacts/'trials/smoke.json').is_file(): raise ValueError('physical smoke did not produce a report; inspect container.log')
    report=s.read_json(artifacts/'trials/smoke.json')
    if result.returncode!=0 or report['failures']: raise ValueError('physical smoke failed; inspect retained trial records')
    return report


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--inside',action='store_true',required=True)
    p.add_argument('--frozen',type=Path,required=True); p.add_argument('--output',type=Path,required=True); p.add_argument('--launcher',choices=c.LAUNCHERS,required=True)
    a=p.parse_args(argv); report=inside(a.frozen,a.output,a.launcher)
    return 1 if report['failures'] else 0


if __name__=='__main__': raise SystemExit(main())
