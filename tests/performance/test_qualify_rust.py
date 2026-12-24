# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Qualification preserves command provenance, failures and all evidence bytes."""
import json
from pathlib import Path
import pytest


def test_qualification_preserves_commands_failures_and_hashes(tmp_path,monkeypatch):
    from scripts.performance import qualify_rust as q
    calls=[]
    def capture(argv):
        if argv[0]=='git':return '' if 'status' in argv else 'f'*40
        if len(argv)>1 and argv[1]=='ps':return ''
        if '{{.Id}}' in argv:return 'sha256:'+'a'*64
        if '{{json .Config.Env}}' in argv:return json.dumps(['AMSFORGE_REVISION='+'f'*40,'AMSFORGE_SOURCE_DIRTY_STATE=clean'])
        raise AssertionError(argv)
    monkeypatch.setattr(q,'_capture',capture)
    def launch(argv,log):
        calls.append(argv)
        mounts=[argv[i+1] for i,x in enumerate(argv[:-1]) if x=='--volume']
        output=Path(next(x[:-len(':/artifacts')] for x in mounts if x.endswith(':/artifacts')))
        (output/'baseline').mkdir()
        policy=argv[argv.index('--event-engine')+1]
        (output/'baseline/summary.json').write_text(json.dumps({'policy':policy}))
        log.write_text('retained '+policy)
        return 0 if policy=='python' else 1
    monkeypatch.setattr(q,'_launch',launch)
    root=tmp_path/'qualification'
    report=q.run_qualification('docker','pinned-image',root)
    assert len(calls)==2
    assert [c[c.index('--event-engine')+1] for c in calls]==['python','rust']
    assert report['status']=='failed'
    assert report['image_identity']=='sha256:'+'a'*64
    assert [r['exit_code'] for r in report['executions']]==[0,1]
    assert all(r['argv']==c for r,c in zip(report['executions'],calls))
    manifest=json.loads((root/'sha256.json').read_bytes())
    q.check_hashes(root,manifest)
    (root/'candidate/baseline/summary.json').write_text('modified')
    with pytest.raises(ValueError):q.check_hashes(root,manifest)
    with pytest.raises(ValueError):q.run_qualification('docker','pinned-image',root)


def test_podman_style_bare_image_identity_is_normalized(tmp_path,monkeypatch):
    from scripts.performance import qualify_rust as q
    def capture(argv):
        if argv[0]=='git':return '' if 'status' in argv else 'f'*40
        if argv[1:3]==['info','--format']:return 'true'
        if '{{.Id}}' in argv:return 'b'*64
        if '{{json .Config.Env}}' in argv:return json.dumps(['AMSFORGE_REVISION='+'f'*40,'AMSFORGE_SOURCE_DIRTY_STATE=clean'])
        raise AssertionError(argv)
    monkeypatch.setattr(q,'_capture',capture)
    prepared=q.prepare('podman','pinned-image',tmp_path/'evidence')
    assert prepared['image_identity']=='sha256:'+'b'*64
