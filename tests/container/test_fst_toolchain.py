# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import json
from pathlib import Path
import shutil
import subprocess
import os
import pytest
from tests.container.test_toolchain_lock import validator


def test_libfst_lock_requires_immutable_source_and_notices(tmp_path):
    root=Path(__file__).parents[2]
    lock=json.loads((root/'docker/toolchain.lock.json').read_bytes())
    assert 'libfst' in lock
    assert validator().load_lock(root/'docker/toolchain.lock.json',architecture='amd64')['libfst']['notices']
    lock['libfst']['commit']='main'
    path=tmp_path/'lock.json'
    path.write_text(json.dumps(lock))
    with pytest.raises(ValueError):
        validator().load_lock(path,architecture='amd64')


def test_fst_helper_source_edits_change_native_input_identity(tmp_path):
    root=Path(__file__).parents[2]
    shutil.copytree(root/'docker',tmp_path/'docker')
    (tmp_path/'native/fst').mkdir(parents=True)
    helper=tmp_path/'native/fst/writer.c'
    helper.write_text('writer input one')
    first=validator().input_digest(tmp_path)
    helper.write_text('writer input two')
    assert validator().input_digest(tmp_path) != first


def tools():
    directory=Path(os.environ.get('AMSFORGE_FST_TOOL_DIR','/opt/amsforge/tools/fst/bin'))
    if not (directory/'amsforge-fst-writer').is_file():
        if os.environ.get('AMSFORGE_REQUIRE_FST_TOOLS')=='1':pytest.fail('required FST tools are unavailable')
        pytest.skip('pinned FST tools are unavailable')
    return directory


def test_native_fst_writer_and_independent_reader_round_trip(tmp_path):
    directory=tools()
    command='header\t-9\t1\nscope\t746f70\nvar\t1\t78\t0\nvar\t1\t79\t1\nupscope\ntime\t0\nvalue\t1\tx\ntime\t1\nvalue\t1\t1\nclose\n'
    outputs=[]
    for name in ('first.fst','second.fst'):
        path=tmp_path/name
        result=subprocess.run([str(directory/'amsforge-fst-writer'),str(path)],input=command,text=True,capture_output=True)
        assert result.returncode==0,result.stderr
        decoded=subprocess.run([str(directory/'amsforge-fst-read'),str(path)],capture_output=True,text=True)
        assert decoded.returncode==0,decoded.stderr
        rows=[json.loads(line) for line in decoded.stdout.splitlines()]
        assert rows[0]=={'kind':'header','timescale_exponent':-9,'variables':2,'aliases':1}
        assert [row['name'] for row in rows if row['kind']=='var']==['x','y']
        assert [(row['time'],row['value']) for row in rows if row['kind']=='value']==[(0,'x'),(1,'1')]
        outputs.append(path.read_bytes())
    assert outputs[0]==outputs[1]


@pytest.mark.parametrize('command', ['header\t-129\t1\n', 'header\t-9\t0\n',
    'header\t-9\t1\nvar\t1\t78\t0\ntime\t0\nvalue\t1\t2\nclose\n',
    'header\t-9\t1\nvar\t1\t78\t0\ntime\t18446744073709551616\nclose\n'])
def test_native_writer_rejects_invalid_input_without_artifact(tmp_path,command):
    directory=tools()
    path=tmp_path/'bad.fst'
    result=subprocess.run([str(directory/'amsforge-fst-writer'),str(path)],input=command,text=True,capture_output=True)
    assert result.returncode!=0
    assert not path.exists()
