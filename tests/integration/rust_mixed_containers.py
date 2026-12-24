# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Revision-bound installed Rust/ngspice acceptance with retained evidence."""
import functools
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
from fractions import Fraction

ROOT=Path(__file__).resolve().parents[2]

def selected_image(launcher):
    import pytest
    required=os.environ.get('AMSFORGE_REQUIRE_RUST_MIXED')=='1'
    image=os.environ.get('AMSFORGE_RUST_MIXED_IMAGE')
    reason=None
    if not image:reason='Rust mixed image selection is missing'
    elif not shutil.which(launcher):reason=f'{launcher} is unavailable'
    else:
        try:
            result=subprocess.run([launcher,'info'],capture_output=True,timeout=30)
            if result.returncode:reason=f'{launcher} engine is unavailable'
        except (OSError,subprocess.TimeoutExpired):reason=f'{launcher} engine is unavailable'
    if reason:
        if required:pytest.fail(reason)
        pytest.skip(reason)
    return image

def run_acceptance(launcher,image,artifacts):
    from tests.integration.container_execution import run_container
    from tests.integration.test_container_mixed_cli import user_args
    artifacts=Path(artifacts);artifacts.mkdir(parents=True,exist_ok=True)
    expected=os.environ.get('AMSFORGE_RUST_MIXED_REVISION') or subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()
    assert not subprocess.check_output(['git','status','--porcelain'],cwd=ROOT,text=True),'qualification requires a clean committed checkout'
    identity=subprocess.check_output([launcher,'image','inspect','--format','{{.Id}}',image],text=True).strip()
    results=[];commands=[]
    for repeat in (1,2):
        out=artifacts/f'run-{repeat}';out.mkdir()
        command=[launcher,'run','--rm','--network','none','--read-only','--tmpfs','/tmp:rw,nosuid,size=256m',
            *user_args(launcher),'--volume',f'{out}:/artifacts',
            '--volume',f'{Path(__file__).resolve()}:/opt/amsforge/source/tests/integration/rust_mixed_containers.py:ro',
            '--workdir','/artifacts',
            '--env','PYTHONPATH=/opt/amsforge/source','--env','OMP_NUM_THREADS=1',
            '--env','AMSFORGE_REQUIRE_NGSPICE_COSIM=1','--env','AMSFORGE_REQUIRE_RUST_RUNTIME=1',
            '--entrypoint','/opt/amsforge/venv/bin/python',image,
            '/opt/amsforge/source/tests/integration/rust_mixed_containers.py','/artifacts']
        result=run_container(command,timeout=1800)
        (out/'container.stdout').write_text(result.stdout);(out/'container.stderr').write_text(result.stderr)
        commands.append(command)
        assert result.returncode==0,result.stdout+result.stderr
        data=json.loads((out/'cases.json').read_bytes())
        assert data['identity']['revision']==expected
        assert data['identity']['dirty']=='clean'
        assert data['identity']['engine']['protocol_version']==4
        assert data['identity']['python']=='3.12.3'
        results.append(data)
    assert results[0]['identity']==results[1]['identity']
    assert results[0]['semantics']==results[1]['semantics']
    report=dict(schema_version='1.0',status='accepted',launcher=launcher,image=image,image_id=identity,
        revision=expected,repeats=2,commands=commands,runs=results,
        harness_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    (artifacts/'acceptance.json').write_text(json.dumps(report,sort_keys=True,indent=2)+'\n')
    return report

def _probe_options(project,config,deck,requests):
    from amsforge.project import load_project
    from amsforge.elaboration import elaborate_project
    from amsforge.project_commands import compile_project
    from amsforge.bridges.config import parse_bridge_config
    from amsforge.probes import ProbeContext,ProbeConfig,ProbeRequest,validate_probes,standard_operations,build_probe_environment,render_probe_artifact
    source=load_project(project);cfg=parse_bridge_config(Path(config).read_text(),str(config))
    context=ProbeContext(elaborate_project(source),compile_project(source,cfg),cfg)
    environment=build_probe_environment(context,deck_bytes=Path(deck).read_bytes())
    result=validate_probes(context,ProbeConfig(tuple(ProbeRequest(path,operation) for path,operation in requests)),registry=standard_operations(),environment=environment)
    assert result.status=='valid'
    plan=Path(project).parent/'qualified-probes.json';policy=Path(project).parent/'qualified-recording.json'
    plan.write_text(render_probe_artifact(result.probe_plan))
    policy.write_text('{"schema_version":"1.0","accepted_analog_samples":false}')
    return ['--probe-plan',str(plan),'--recording-policy',str(policy)]

def _hashes(path,names):
    return {name:hashlib.sha256((path/name).read_bytes()).hexdigest() for name in names}

def _inside(root):
    import amsforge
    from amsforge.runtime.rust_core.loader import load_runtime
    from amsforge.runtime.rust_core.provenance import runtime_identity
    from amsforge.runtime.cosim import CosimCoordinator
    from amsforge.probes.recording.reader import RecordingReader
    from unittest.mock import patch
    from amsforge import cli
    from tests.integration.source_cross_containers import _inside as source_acceptance
    from tests.backend import test_ngspice_cosim_integration as rc
    assert '/opt/amsforge/venv/' in amsforge.__file__,amsforge.__file__
    assert os.environ['AMSFORGE_SOURCE_DIRTY_STATE']=='clean'
    engine=runtime_identity();assert engine['protocol_version']==4
    build=json.loads(load_runtime().BUILD_IDENTITY)
    assert build['rustc'].startswith('rustc 1.75.0 ') and build['cargo'].split()[:2]==['cargo','1.75.0']
    package=json.loads(Path('/opt/amsforge/rust-build/build.json').read_bytes())
    identity=dict(revision=os.environ['AMSFORGE_REVISION'],dirty='clean',engine=engine,python=platform.python_version(),
        wheel_sha256=package['wheel_sha256'],sdist_sha256=package['sdist_sha256'],build=build)
    semantics={}
    original=cli.main
    trace_names=('events.ndjson','assignments.ndjson','state.json','synchronization.ndjson')
    for selected in ('python','rust'):
        engine_root=root/selected;engine_root.mkdir()
        source_root=engine_root/'source';source_root.mkdir()
        def selected_main(args):
            args=list(args)
            if args[0]=='simulate':
                args+=['--event-engine',selected]
                project=Path(args[args.index('--project')+1])
                if project.parent.name!='large-feedback':
                    args+=_probe_options(project,Path(args[args.index('--bridges')+1]),Path(args[args.index('--testbench')+1]),(('top.count','event_value'),))
            status=original(args)
            if status==0 and args[0]=='simulate':
                out=Path(args[args.index('--output-dir')+1]);manifest=json.loads((out/'manifest.json').read_bytes())
                assert ('event_engine' in manifest)==(selected=='rust')
                if selected=='rust':assert manifest['event_engine']==engine
                assert list(RecordingReader(out).iter_observations())
            return status
        with patch.object(cli,'main',selected_main):source_acceptance(source_root)
        for name in ('cross-only','half-step','feedback'):
            semantics[f'{selected}/source/{name}']=_hashes(source_root/name/'result',(*trace_names,'probe-observations.ndjson.gz'))
        with patch.object(rc._RUNNER,'CosimCoordinator',functools.partial(CosimCoordinator,event_engine=selected)):
            rc.test_real_ngspice_crossing_drives_des_and_d2a_feedback(engine_root)
        semantics[f'{selected}/rc']=_hashes(engine_root/'rc-feedback',('state.json','events.ndjson','assignments.ndjson','synchronization.ndjson'))
        fixture=Path('/opt/amsforge/source/tests/integration/fixtures/sampled_project')
        sample_root=engine_root/'sampled';sample_root.mkdir()
        # Use the same saved input paths for both engines; only outputs differ.
        project=fixture.with_suffix('.json');config=fixture.with_suffix('.bridges.json');deck=fixture.with_suffix('.cir')
        # Probe files must be writable; copy fixture inputs into this run directory.
        for suffix in ('.json','.vams','.bridges.json','.cir'):
            shutil.copy2(fixture.with_suffix(suffix),sample_root/('sampled_project'+suffix))
        project=sample_root/'sampled_project.json';config=sample_root/'sampled_project.bridges.json';deck=sample_root/'sampled_project.cir'
        probe=_probe_options(project,config,deck,(('sampled_project.clk','event_value'),('sampled_project.sample','bridge_value')))
        out=sample_root/'result'
        assert original(['simulate','--event-engine',selected,'--project',str(project),'--bridges',str(config),'--testbench',str(deck),'--until-tick','500000','--output-dir',str(out),*probe])==0
        manifest=json.loads((out/'manifest.json').read_bytes())
        assert ('event_engine' in manifest)==(selected=='rust')
        mapping=json.loads((out/'origin-map.json').read_bytes())
        clock=next(row['symbol'] for row in mapping['symbols'] if row['qualified']=='sampled_project.clk')
        assignments=[json.loads(line) for line in (out/'assignments.ndjson').read_bytes().splitlines()]
        edges=[Fraction(row['time']['numerator'],row['time']['denominator'])*10**15 for row in assignments if row['target']==clock]
        assert edges==[49777*i for i in range(1,11)]
        assert list(RecordingReader(out).iter_observations())
        semantics[f'{selected}/sampled']=_hashes(out,(*trace_names,'sampled-voltages.ndjson','probe-observations.ndjson.gz'))
    for name in ('source/cross-only','source/half-step','source/feedback','rc','sampled'):
        assert semantics['python/'+name]==semantics['rust/'+name],name
    # Recheck saved Rust source evidence with the optional extension blocked.
    offline='import sys;sys.modules["amsforge_rust_runtime"]=None;from amsforge.verification.source_cross import validate_saved_source_cross;assert validate_saved_source_cross(sys.argv[1])["status"]=="verified"'
    result=subprocess.run([sys.executable,'-c',offline,str(root/'rust/source/feedback/result')],capture_output=True,text=True)
    (root/'offline.log').write_text(result.stdout+result.stderr);assert result.returncode==0,result.stdout+result.stderr
    report=dict(identity=identity,semantics=semantics,engines=['python','rust'],cases=['rc','sampled','source/cross-only','source/half-step','source/feedback'],offline='verified')
    (root/'cases.json').write_text(json.dumps(report,sort_keys=True,indent=2)+'\n')

if __name__=='__main__':_inside(Path(sys.argv[1]))
