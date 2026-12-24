# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Repeat physical and public CLI gates against an installed clean image."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from fractions import Fraction


def selected_image(launcher):
    import pytest
    required = os.environ.get('AMSFORGE_REQUIRE_SOURCE_CROSS') == '1'
    image = os.environ.get('AMSFORGE_SOURCE_CROSS_IMAGE')
    reason = None
    if not image:
        reason = 'source-cross image selection is missing'
    elif shutil.which(launcher) is None:
        reason = f'{launcher} is unavailable'
    else:
        try:
            result = subprocess.run([launcher, 'info'], capture_output=True, timeout=30)
            if result.returncode:
                reason = f'{launcher} engine is unavailable'
        except (OSError, subprocess.TimeoutExpired):
            reason = f'{launcher} engine is unavailable'
    if reason:
        if required:
            pytest.fail(reason)
        pytest.skip(reason)
    return image


def run_acceptance(launcher, image, temporary):
    from tests.integration.container_execution import run_container
    from tests.integration.native_xspice_containers import image_id
    root = Path(os.environ.get('AMSFORGE_SOURCE_CROSS_ARTIFACTS', temporary)) / launcher
    root.mkdir(parents=True, exist_ok=True)
    identity = image_id(launcher, image)
    script = Path(__file__).resolve()
    user = []
    if launcher == 'podman':
        info = subprocess.run(['podman', 'info', '--format', '{{.Host.Security.Rootless}}'],
                              capture_output=True, text=True, timeout=30, check=True)
        user = ['--user', '0:0' if info.stdout.strip() == 'true' else f'{os.getuid()}:{os.getgid()}']
    results = []
    for repeat in (1, 2):
        artifacts = root / f'run-{repeat}'
        artifacts.mkdir()
        command = [launcher, 'run', '--rm', '--read-only', '--tmpfs', '/tmp:rw,nosuid,size=256m',
                   *user, '--volume', f'{artifacts}:/artifacts',
                   '--volume', f'{script}:/harness.py:ro', '--workdir', '/artifacts',
                   '--env', 'PYTHONPATH=/opt/amsforge/source', '--env', 'OMP_NUM_THREADS=1',
                   '--env', 'AMSFORGE_REQUIRE_NGSPICE_COSIM=1',
                   '--entrypoint', '/opt/amsforge/venv/bin/python', image,
                   '/harness.py', '/artifacts']
        result = run_container(command, timeout=900)
        (artifacts / 'container.stdout').write_text(result.stdout)
        (artifacts / 'container.stderr').write_text(result.stderr)
        assert result.returncode == 0, result.stdout + result.stderr
        results.append(json.loads((artifacts / 'cases.json').read_text()))
    assert results[0]['identity'] == results[1]['identity']
    assert results[0]['semantics'] == results[1]['semantics']
    report = dict(status='accepted', repeats=2, image_id=identity,
                  harness_sha256=hashlib.sha256(script.read_bytes()).hexdigest(), runs=results)
    (root / 'acceptance.json').write_text(json.dumps(report, sort_keys=True, indent=2)+'\n')
    return report


def _inside(root):
    from tests.cross_helpers import SOURCE, cross_project
    from amsforge.cli import main
    import amsforge
    assert '/opt/amsforge/venv/' in amsforge.__file__, amsforge.__file__
    assert os.environ['AMSFORGE_SOURCE_DIRTY_STATE'] == 'clean'
    library = Path(os.environ['AMSFORGE_NGSPICE_SHARED_LIBRARY']).resolve()
    identity = dict(revision=os.environ['AMSFORGE_REVISION'], dirty='clean',
                    library_sha256=hashlib.sha256(library.read_bytes()).hexdigest())
    sidecar = Path(str(library)+'.source-cross.json')
    identity['capability_sha256'] = hashlib.sha256(sidecar.read_bytes()).hexdigest()
    (root/'qualified-capability.json').write_bytes(sidecar.read_bytes())
    record = subprocess.run([sys.executable, '/opt/amsforge/toolchain.py', 'verify-record',
        '--root','/opt/amsforge','--lock','/opt/amsforge/source/docker/toolchain.lock.json',
        '--record','/opt/amsforge/toolchain-record.json'],text=True,capture_output=True)
    (root/'toolchain.log').write_text(record.stdout+record.stderr)
    assert record.returncode == 0, record.stdout+record.stderr
    physical = subprocess.run([sys.executable, '-m', 'pytest', '-q',
        '/opt/amsforge/source/tests/backend/test_ngspice_source_cross_physical.py',
        '/opt/amsforge/source/tests/backend/test_ngspice_crossing_physical.py',
        '/opt/amsforge/source/tests/backend/test_ngspice_discontinuity_physical.py',
        '-k', 'not legacy', '--basetemp', str(root/'physical')], text=True, capture_output=True)
    (root/'physical.log').write_text(physical.stdout+physical.stderr)
    assert physical.returncode == 0, physical.stdout+physical.stderr
    assert 'skipped' not in physical.stdout, physical.stdout
    semantics = {}
    timings = {}
    for name in ('cross-only', 'half-step', 'feedback'):
        case = root/name
        case.mkdir()
        source = SOURCE
        if name == 'feedback':
            source = source.replace('module top(clk)', 'module top(control,clk)').replace(
                'output clk;', 'input control; electrical control; output clk;').replace(
                'idtmod(1e9,', 'idtmod(1e9+1e8*V(control),').replace('count=count+1', 'count=1')
        project, config, deck = cross_project(case, source=source)
        cfg = json.loads(config.read_text())
        if name == 'half-step':
            cfg['backends']['ngspice']['max_step_seconds']['denominator'] *= 2
        if name == 'feedback':
            cfg['bridges']['d2a'] = [dict(id='drive', source='top.count', channel='drive',
                quantity='voltage', value_map=[[0,0.0],[1,0.01]], update='ideal')]
            cfg['backends']['ngspice']['d2a'] = [dict(channel='drive', source_name='Vcontrol', source_kind='voltage')]
            deck.write_text('Source feedback\npre_osdi model.osdi\n.model af_instance af_model\nVcontrol ctl 0 dc 0 external\nN1 ctl clk af_instance\n.tran 1p 4n\n.end\n')
        config.write_text(json.dumps(cfg))
        profile = case/'solver.json'
        profile.write_text(json.dumps(dict(schema_version='1.0', backend='ngspice',
            options=dict(reltol=1e-9, abstol=1e-15, vntol=1e-12))))
        out = case/'result'
        assert main(['simulate','--project',str(project),'--bridges',str(config),
            '--testbench',str(deck),'--solver-profile',str(profile),'--until-tick','4000',
            '--output-dir',str(out)]) == 0
        assert main(['verify',str(out),'--source-cross','--output-dir',str(case/'verified')]) == 0
        rows = [json.loads(line) for line in (out/'source-cross-notifications.ndjson').read_text().splitlines()]
        times = [Fraction(r['time']['numerator'],r['time']['denominator']) for r in rows]
        expected = [Fraction(1,2*10**9)+Fraction(k,1001*10**6 if name=='feedback' else 10**9) for k in range(4)]
        assert len(times) == 4
        assert all(abs(a-b)<=Fraction(1,10**15) for a,b in zip(times,expected)), (name,times,expected)
        assert times[-1] < Fraction(4,10**9)
        assignments = [json.loads(line) for line in (out/'assignments.ndjson').read_text().splitlines()]
        values = [r['value'] for r in assignments]
        assert values == ([1]*4 if name=='feedback' else [1,2,3,4]), values
        state = json.loads((out/'state.json').read_text())
        assert state['final_time'] == dict(numerator=1,denominator=250000000)
        semantics[name] = dict(assignments=[{k:r[k] for k in ('process_id','statement_id','target','value')} for r in assignments], state=state)
        timings[name] = rows
    a = timings['cross-only']; b = timings['half-step']
    assert all(abs(Fraction(x['time']['numerator'],x['time']['denominator'])-
                   Fraction(y['time']['numerator'],y['time']['denominator']))<=Fraction(1,10**15) for x,y in zip(a,b))
    refused = root/'refused'; refused.mkdir()
    project, config, _ = cross_project(refused, source=SOURCE.replace('count=count+1','count=V(clk)'))
    assert main(['compile','--project',str(project),'--bridges',str(config),
                 '--backend','ngspice','--output-dir',str(refused/'result')]) != 0
    assert not (refused/'result').exists()
    # Keep the observed tight-profile large discontinuity as a refusal control.
    large = root/'large-feedback'; large.mkdir()
    project, config, deck = cross_project(large, source=source)
    cfg['bridges']['d2a'][0]['value_map'][1][1] = 1.0
    config.write_text(json.dumps(cfg))
    deck.write_bytes((root/'feedback'/'testbench.cir').read_bytes())
    assert main(['simulate','--project',str(project),'--bridges',str(config),
        '--testbench',str(deck),'--solver-profile',str(root/'feedback'/'solver.json'),
        '--until-tick','4000','--output-dir',str(large/'result')]) != 0
    assert not (large/'result').exists()
    (root/'raw-sha256.json').write_text(json.dumps({str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob('*')) if p.is_file()},sort_keys=True,indent=2)+'\n')
    (root/'cases.json').write_text(json.dumps(dict(identity=identity, semantics=semantics, timings=timings),sort_keys=True,indent=2)+'\n')


if __name__ == '__main__':
    _inside(Path(sys.argv[1]))
