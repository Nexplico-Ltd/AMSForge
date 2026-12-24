# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import zipfile
import pytest
from tests.integration.backend_inspection_containers import selected_image, validate_installed_package
from tests.integration.container_execution import run_container

ROOT=Path(__file__).resolve().parents[2]


@pytest.mark.parametrize('launcher',['docker','podman'])
def test_installed_backend_inspection(launcher,tmp_path):
    image=selected_image(launcher)
    wheel_path=os.environ.get('AMSFORGE_INSPECTION_WHEEL')
    assert wheel_path,'AMSFORGE_INSPECTION_WHEEL is required for selected inspection gates'
    wheel=Path(wheel_path).resolve(strict=True)
    with zipfile.ZipFile(wheel) as archive:
        for path in (ROOT/'src/amsforge').rglob('*'):
            if path.is_file() and path.suffix in ('.py','.json','.vams','.lark'):
                assert archive.read(path.relative_to(ROOT/'src').as_posix())==path.read_bytes(),str(path)
    parent=Path(os.environ.get('AMSFORGE_INSPECTION_ARTIFACTS',tmp_path))
    out=parent/launcher; out.mkdir(parents=True,exist_ok=False)
    (out/'wheels').mkdir(); shutil.copyfile(wheel,out/'wheels'/wheel.name)
    shutil.copyfile(ROOT/'tests/backend/run_inspection_installed_gate.py',out/'run-gate.py')
    result=run_container([launcher,'run','--rm','--network','none','--read-only',
        '--user','0:0','--tmpfs','/tmp:rw,size=1g','--volume',f'{out}:/artifacts',
        '--workdir','/tmp','--env','PYTHONDONTWRITEBYTECODE=1','--env','OMP_NUM_THREADS=1',
        '--entrypoint','/opt/amsforge/venv/bin/python',image,'/artifacts/run-gate.py'],timeout=600)
    (out/'container.stdout').write_text(result.stdout); (out/'container.stderr').write_text(result.stderr)
    assert result.returncode==0,result.stdout+result.stderr
    meta=json.loads((out/'gate.json').read_bytes()); validate_installed_package(meta['package'])
    assert meta['wheel_sha256']==hashlib.sha256(wheel.read_bytes()).hexdigest()
    with zipfile.ZipFile(wheel) as archive:
        assert meta['package']['sha256']==hashlib.sha256(archive.read('amsforge/__init__.py')).hexdigest()
    revision=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()
    (out/'identity.json').write_text(json.dumps(dict(image=image,source_revision=revision,wheel_sha256=meta['wheel_sha256']),sort_keys=True)+'\n')
