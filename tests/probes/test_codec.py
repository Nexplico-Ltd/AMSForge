# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import json
import pytest


def test_inventory_and_valid_plan_roundtrip(make_context):
    from amsforge.probes.codec import render_probe_artifact,read_probe_artifact
    from amsforge.probes.inventory import get_signal_inventory
    from .test_validation import validated
    for kind,artifact in [('inventory',get_signal_inventory(make_context())),('validated-plan',validated(make_context()).probe_plan),('result',validated(make_context()))]:
        text=render_probe_artifact(artifact)
        assert text.endswith('\n')
        assert read_probe_artifact(text.encode(),artifact_kind=kind)==artifact


def test_codec_version_fields_types_and_duplicate_keys(make_context):
    from amsforge.probes.codec import render_probe_artifact,read_probe_artifact,ProbeArtifactError
    from amsforge.probes.inventory import get_signal_inventory
    data=json.loads(render_probe_artifact(get_signal_inventory(make_context())))
    data['optional_future_metadata']='okay'
    assert read_probe_artifact(json.dumps(data).encode(),artifact_kind='inventory').signals
    for field,value in [('schema_version','2.0'),('signals','wrong')]:
        bad={**data,field:value}
        with pytest.raises(ProbeArtifactError):read_probe_artifact(json.dumps(bad).encode(),artifact_kind='inventory')
    with pytest.raises(ProbeArtifactError):read_probe_artifact(b'{"a":1,"a":2}',artifact_kind='inventory')


def test_codec_rejects_contradictory_result(make_context):
    from amsforge.probes.codec import render_probe_artifact,read_probe_artifact,ProbeArtifactError
    from .test_validation import validated
    data=json.loads(render_probe_artifact(validated(make_context())))
    data['status']='invalid'
    with pytest.raises(ProbeArtifactError):read_probe_artifact(json.dumps(data).encode(),artifact_kind='result')
