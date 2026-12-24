# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
import json
import os
from pathlib import Path
import pytest
from tests.probes.test_recording_reader import make_recording


def api():
    from amsforge.probes.inspection.inputs import InspectionInputs
    from amsforge.probes.inspection.model import InspectionError
    return InspectionInputs,InspectionError


def test_pair_only_snapshot_and_recheck(tmp_path,make_context):
    Inputs,E=api()
    run,meta=make_recording(tmp_path,make_context)
    with Inputs(run) as inputs:
        root=inputs.root
        assert inputs.metadata==meta
        assert dict(inputs.availability)['assignments.ndjson']=='unavailable'
        assert len(dict(inputs.digests))==2
        assert root!=run and root.is_dir()
        inputs.recheck()
    assert not root.exists()


@pytest.mark.parametrize('change', ['appear','replace','edit','remove'])
def test_detect_changes(tmp_path,make_context,change):
    Inputs,E=api();run,_=make_recording(tmp_path,make_context)
    with Inputs(run) as inputs:
        p=run/'probe-recording.json'
        if change=='appear':(run/'assignments.ndjson').write_text('')
        if change=='replace':
            data=p.read_bytes();p.unlink();p.write_bytes(data)
        if change=='edit':p.write_bytes(p.read_bytes()+b' ')
        if change=='remove':p.unlink()
        with pytest.raises(E):inputs.recheck()


@pytest.mark.parametrize('content', ['{"a":1,"a":2}\n','{', '{"schema_version":"9.0"}\n','{"x":NaN}\n','['+' '*1048576+']\n'])
def test_malformed_optional_trace_fails(tmp_path,make_context,content):
    Inputs,E=api();run,_=make_recording(tmp_path,make_context)
    (run/'assignments.ndjson').write_text(content)
    with pytest.raises(E):
        with Inputs(run):pass


@pytest.mark.parametrize('kind',['symlink','directory','fifo'])
def test_nonregular_optional_fails_without_blocking(tmp_path,make_context,kind):
    Inputs,E=api();run,_=make_recording(tmp_path,make_context)
    p=run/'assignments.ndjson'
    if kind=='symlink':p.symlink_to(run/'probe-recording.json')
    if kind=='directory':p.mkdir()
    if kind=='fifo':os.mkfifo(p)
    with pytest.raises(E):
        with Inputs(run):pass


def test_manifest_binds_pair_and_cleanup_on_interruption(tmp_path,make_context,monkeypatch):
    Inputs,E=api();run,meta=make_recording(tmp_path,make_context)
    from amsforge.probes.recording.reader import file_digest
    manifest={'probe_recording':{'schema_version':'1.0','artifacts':{'probe-recording.json':file_digest(run/'probe-recording.json'),'probe-observations.ndjson.gz':meta.stream_sha256}}}
    (run/'manifest.json').write_text(json.dumps(manifest))
    with Inputs(run) as inputs:
        assert dict(inputs.bindings)['probe-recording.json']=='recording_bound'
        root=inputs.root
        with pytest.raises(KeyboardInterrupt):
            with Inputs(run) as interrupted:
                interrupted_root=interrupted.root
                raise KeyboardInterrupt
        assert not interrupted_root.exists()
    assert not root.exists()
    manifest['probe_recording']['artifacts']['probe-recording.json']='0'*64
    (run/'manifest.json').write_text(json.dumps(manifest))
    with pytest.raises(E,match='digest'):
        with Inputs(run):pass


def test_snapshot_disk_failure_cleans_owned_directory(tmp_path,make_context,monkeypatch):
    Inputs,E=api();run,_=make_recording(tmp_path,make_context)
    import amsforge.probes.inspection.inputs as module
    real=module.tempfile.TemporaryDirectory
    roots=[]
    def temporary(*args,**kwargs):
        temp=real(*args,**kwargs);roots.append(Path(temp.name));return temp
    monkeypatch.setattr(module.tempfile,'TemporaryDirectory',temporary)
    def fail(*args,**kwargs):raise OSError('disk full')
    monkeypatch.setattr(module.shutil,'copyfileobj',fail)
    with pytest.raises(OSError):
        with Inputs(run):pass
    assert roots and all(not p.exists() for p in roots)
