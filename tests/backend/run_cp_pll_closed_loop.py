# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
"""Bound the real CLI process, then independently verify the complete run."""
import argparse
import json
import os
from pathlib import Path
import resource
import runpy
import subprocess
import sys
import time
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from tests.integration.cp_pll_closed_loop_checks import correlate,digest,normalize

ROOT=Path('/workspace/benchmarks/cp_pll')
ARTIFACTS=Path('/artifacts')


def container_peak():
    try:return int(Path('/sys/fs/cgroup/memory.peak').read_text())
    except (OSError,ValueError):return None


def run_bounded(command,folder,*,timeout,rss_limit_bytes):
    folder=Path(folder);start=time.monotonic();peak=0;reason=None
    with (folder/'process.stdout').open('w') as out,(folder/'process.stderr').open('w') as error:
        process=subprocess.Popen(command,stdout=out,stderr=error)
        while process.poll() is None:
            try:
                status=Path(f'/proc/{process.pid}/status').read_text()
                value=next(line.split()[1] for line in status.splitlines() if line.startswith('VmHWM:'))
                peak=max(peak,int(value)*1024)
            except (OSError,StopIteration):pass
            if time.monotonic()-start>timeout:reason='wall timeout'
            elif peak>rss_limit_bytes:reason='parent Python RSS limit'
            if reason:
                process.terminate()
                try:process.wait(timeout=5)
                except subprocess.TimeoutExpired:process.kill();process.wait()
                break
            time.sleep(.02)
        code=process.wait()
    return dict(status='completed' if code==0 and reason is None else 'failed',reason=reason,
       returncode=code,wall_seconds=time.monotonic()-start,parent_python_peak_rss_bytes=peak,
       container_peak_memory_bytes=container_peak())


def cli_arguments(name):
    return ['simulate','--project',str(ROOT/'pll.project.json'),'--bridges',str(ARTIFACTS/'runtime.bridges.json'),
       '--testbench',str(ARTIFACTS/'runtime.cir'),'--numerical-policy',str(ROOT/'closed_loop_policy.json'),
       '--until-tick','40000000000','--output-dir',str(ARTIFACTS/name)]


def execute(name):
    sys.argv=['amsforge',*cli_arguments(name)]
    try:runpy.run_module('amsforge',run_name='__main__')
    finally:
        (ARTIFACTS/(name+'-parent-memory.json')).write_text(json.dumps(dict(
            parent_python_peak_rss_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024))+'\n')


def main(args):
    if args.execute:execute(args.name);return
    policy=json.loads((ROOT/'closed_loop_policy.json').read_text());config=json.loads((ROOT/'pll.bridges.json').read_text())
    config['backends']['ngspice']['max_step_seconds']=dict(numerator=args.step_ps,denominator=10**12)
    # A fixed captured path retains configuration provenance and canonical IR bytes.
    (ARTIFACTS/'runtime.bridges.json').write_text(json.dumps(config,sort_keys=True,indent=2)+'\n')
    step=f'{args.step_ps}e-12'
    (ARTIFACTS/'runtime.cir').write_text((ROOT/'pll.cir').read_text().replace('.tran 1e-11 4e-5 0 1e-11',f'.tran {step} 4e-5 0 {step}'))
    logs=ARTIFACTS/(args.name+'-process');logs.mkdir()
    resources=run_bounded([sys.executable,'-B',__file__,'--name',args.name,'--step-ps',str(args.step_ps),'--execute'],
       logs,timeout=policy['loop']['wall_timeout_seconds'],rss_limit_bytes=policy['loop']['parent_python_peak_rss_bytes'] if args.step_ps==10 else 2**63)
    memory=ARTIFACTS/(args.name+'-parent-memory.json')
    if memory.is_file():resources.update(json.loads(memory.read_text()))
    report=dict(status='failed',resources=resources,step_ps=args.step_ps)
    path=ARTIFACTS/(args.name+'-acceptance.json')
    try:
        if resources['status']!='completed':raise ValueError(resources['reason'] or 'CLI process failed')
        if args.step_ps==10 and resources['parent_python_peak_rss_bytes']>policy['loop']['parent_python_peak_rss_bytes']:raise ValueError('parent Python RSS limit')
        output=ARTIFACTS/args.name;manifest=json.loads((output/'manifest.json').read_text())
        if manifest['status']!='completed' or manifest['until_tick']!=40000000000:raise ValueError('incomplete run manifest')
        if manifest['numerical_policy_sha256']!=digest(ROOT/'closed_loop_policy.json'):raise ValueError('policy hash mismatch')
        supervision=manifest.get('execution_supervision')
        if not isinstance(supervision,dict) or supervision.get('mode')!='process-group-worker':raise ValueError('missing mixed-project process supervision')
        resources['combined_peak_rss_bytes']=supervision['combined_peak_rss_bytes']
        if args.step_ps==10 and resources['combined_peak_rss_bytes']>policy['loop']['parent_python_peak_rss_bytes']:raise ValueError('combined parent-worker RSS limit')
        normalize(output)
        report.update(correlate(output/'edges-normalized.ndjson',output/'voltages-normalized.ndjson',policy))
        resources['container_peak_memory_bytes']=container_peak()
        report.update(status='accepted',manifest=manifest,reference_provenance_sha256=digest(ROOT/'reference/provenance.json'),
            adaptation_provenance_sha256=digest(ROOT/'closed_loop_provenance.json'),
            trace_sha256={n:digest(output/n) for n in ('assignments.ndjson','voltages.ndjson','sampled-voltages.ndjson')})
    except Exception as error:
        report['error']=str(error);path.write_text(json.dumps(report,sort_keys=True,indent=2)+'\n');raise
    path.write_text(json.dumps(report,sort_keys=True,indent=2)+'\n')


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--name',required=True);parser.add_argument('--step-ps',type=int,choices=(10,2),required=True);parser.add_argument('--execute',action='store_true')
    main(parser.parse_args())
