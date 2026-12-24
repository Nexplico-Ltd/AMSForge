# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version 2.0.
import json
from types import SimpleNamespace
import pytest
from amsforge.probes.recording.reader import RecordingReader, RecordingError

BLOCK={'schema_version':'1.0','engine':'rust','distribution_version':'0.4.0','protocol_version':2,'extension_sha256':'a'*64}


def reader(run,identity,require_manifest=True):
    provenance=(('execution_identity',json.dumps(identity)),)
    return SimpleNamespace(run=run,_require_manifest=require_manifest,metadata=SimpleNamespace(provenance=provenance))


def test_rust_claim_without_manifest_is_rejected(tmp_path):
    with pytest.raises(RecordingError) as error:
        RecordingReader._validate_engine_identity(reader(tmp_path,{'event_engine':BLOCK}))
    assert 'manifest' in str(error.value)


def test_python_recording_without_manifest_is_still_accepted(tmp_path):
    RecordingReader._validate_engine_identity(reader(tmp_path,{}))


def test_matching_manifest_is_accepted(tmp_path):
    (tmp_path/'manifest.json').write_text(json.dumps({'event_engine':BLOCK}))
    RecordingReader._validate_engine_identity(reader(tmp_path,{'event_engine':BLOCK}))


def test_staged_rust_recording_may_precede_its_manifest(tmp_path):
    RecordingReader._validate_engine_identity(reader(tmp_path,{'event_engine':BLOCK},require_manifest=False))
