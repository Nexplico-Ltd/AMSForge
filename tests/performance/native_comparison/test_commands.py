# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Commands preserve production boundaries and isolate captured Python imports."""
import importlib
import os
from pathlib import Path
import subprocess
import sys
import pytest
from scripts.performance.native_comparison import contracts as c, storage as s
from tests.performance.native_comparison.test_controls import repo


def api():
    try: return importlib.import_module('scripts.performance.native_comparison.commands')
    except ModuleNotFoundError: pytest.fail('production comparison commands are missing')


@pytest.mark.parametrize('arm', c.ARMS)
@pytest.mark.parametrize('boundary',['worker','cli'])
def test_exact_production_route(tmp_path, arm, boundary, repo):
    cmd=api()
    from scripts.performance.native_comparison.capture import prepare_case
    from scripts.performance.native_comparison import controls
    case=prepare_case(c.case_definitions()[3],tmp_path/'case')
    root,sha=repo; snapshots=controls.capture(root,sha,sha,tmp_path/'controls')
    frozen={'capture':{'cases':[case]*16,'controls':snapshots},'execution':{
        'python':sys.executable,'native_worker':'/native','environment':dict(os.environ),'packages':[]}}
    trial=next(r for r in c.schedule() if r['case_index']==3 and r['arm']==arm and r['boundary']==boundary)
    argv,env=cmd.build(trial,frozen,tmp_path/'trial',supervisor_fd=20 if boundary=='worker' else None)
    assert '--output-dir' in argv if boundary=='cli' else '--output-dir' not in argv
    if boundary=='worker':
        if arm=='N': assert argv[:2]==['/native','run']
        elif arm in ('P','H'):
            assert 'amsforge.prepared_mixed.python_worker' in argv
            assert argv[argv.index('--backend')+1]==('python' if arm=='P' else 'rust-hybrid')
        else: assert 'amsforge.project_job_worker' in argv and case['raw_bundle'] in argv
    else:
        assert ('--event-engine' if arm.startswith('shipping') else '--cosim-backend') in argv
    if arm.startswith('shipping'):
        assert env['PYTHONPATH']==str(Path(snapshots[arm]['package']).parent)
        assert env['PYTHONSAFEPATH']=='1'


def test_shipping_import_uses_snapshot_not_ambient_checkout(tmp_path, repo):
    cmd=api()
    from scripts.performance.native_comparison import controls
    root,sha=repo; captured=controls.capture(root,sha,sha,tmp_path/'controls')
    env=cmd.control_environment(dict(os.environ,PYTHONPATH='/untrusted'),captured['shipping-before'])
    result=subprocess.run([sys.executable,'-B','-P','-c','import amsforge; print(amsforge.__file__)'],env=env,cwd=tmp_path,text=True,capture_output=True,check=True)
    assert result.stdout.strip()==str(Path(captured['shipping-before']['package'])/'__init__.py')


def test_observed_engine_uses_product_identity_blocks():
    cmd=api()
    cmd.validate_engine({},'P',{})
    cmd.validate_engine({},'shipping-before',{})
    with pytest.raises(ValueError): cmd.validate_engine({'event_engine':'python'},'P',{})
    identity={'engine':'rust','worker_sha256':'a'*64}
    cmd.validate_engine({'event_engine':identity},'N',{'native_engine':identity})
    with pytest.raises(ValueError): cmd.validate_engine({'event_engine':dict(identity,worker_sha256='b'*64)},'N',{'native_engine':identity})
