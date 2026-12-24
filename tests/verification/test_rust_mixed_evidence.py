# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
"""Saved Rust mixed runs retain independent extension-free evidence checks."""
import json
import subprocess
import sys
import pytest
from tests.integration.test_source_cross_cli import scripted_run
from tests.verification.test_source_cross_evidence import rewrite_hash
from amsforge.verification.source_cross import validate_saved_source_cross

pytestmark=pytest.mark.rust_native

def test_rust_source_cross_recording_replays_without_extension(tmp_path,monkeypatch):
    pytest.importorskip('amsforge_rust_runtime')
    out,project,*_=scripted_run(tmp_path,monkeypatch,event_engine='rust',recording=True,feedback=True)
    for source in project.sources:source.path.unlink()
    project.manifest_path.unlink()
    script="import sys\nsys.modules['amsforge_rust_runtime']=None\nfrom amsforge.verification.source_cross import validate_saved_source_cross\nfrom amsforge.probes.recording.reader import RecordingReader\nassert validate_saved_source_cross(sys.argv[1])['status']=='verified'\nassert list(RecordingReader(sys.argv[1]).iter_observations())\nassert sys.modules.get('amsforge_rust_runtime') is None\n"
    result=subprocess.run([sys.executable,'-c',script,str(out)],capture_output=True,text=True)
    assert result.returncode==0,result.stdout+result.stderr

@pytest.mark.parametrize('damage',['protocol','recording_engine','drop_d2a','reorder','notification_id'])
def test_rust_saved_evidence_rejects_rehashed_damage(tmp_path,monkeypatch,damage):
    pytest.importorskip('amsforge_rust_runtime')
    out,*_=scripted_run(tmp_path,monkeypatch,event_engine='rust',recording=True,feedback=True)
    if damage in ('protocol','recording_engine'):
        path=out/'manifest.json';m=json.loads(path.read_bytes())
        if damage=='protocol':m['event_engine']['protocol_version']=True
        else:m['event_engine']['extension_sha256']='f'*64
        path.write_text(json.dumps(m))
    else:
        name='source-cross-notifications.ndjson' if damage=='notification_id' else 'synchronization.ndjson'
        path=out/name;rows=[json.loads(line) for line in path.read_text().splitlines()]
        if damage=='drop_d2a':rows=[row for row in rows if row['operation']!='d2a-apply']
        elif damage=='reorder':rows[0],rows[1]=rows[1],rows[0]
        else:rows[0]['observation_id']+=1
        path.write_text(''.join(json.dumps(row,sort_keys=True,separators=(',',':'))+'\n' for row in rows));rewrite_hash(out,name)
    with pytest.raises((ValueError,RuntimeError)):validate_saved_source_cross(out)
