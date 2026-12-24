# Copyright 2026 Nexplico Ltd. Licensed under the Apache License, Version
# 2.0. See LICENSE and NOTICE in the project root.
import json
import pytest


def test_yaml_json_config_equivalence_and_locations():
    from amsforge.probes.config import parse_probe_config
    yaml=b'schema_version: "1.0"\nprobes:\n  - select: top.x\n    operation: event_value\n'
    data={'schema_version':'1.0','probes':[{'select':'top.x','operation':'event_value'}]}
    a=parse_probe_config(yaml,format='yaml',source_path='a.yaml')
    b=parse_probe_config(json.dumps(data).encode(),format='json',source_path='b.json')
    assert a.diagnostics==b.diagnostics==()
    assert a.config.probes[0].selector==b.config.probes[0].selector=='top.x'
    assert a.config.probes[0].source_location.start.line==3


@pytest.mark.parametrize('text,format',[
    ('{"schema_version":"1.0","schema_version":"1.0","probes":[]}','json'),
    ('schema_version: "1.0"\nschema_version: "1.0"\nprobes: []','yaml'),
    ('schema_version: "2.0"\nprobes: []','yaml'),
    ('schema_version: "1.0"\nprobes: []','yaml'),
    ('schema_version: "1.0"\nprobes: [{select: top.x, operations: event_value}]','yaml'),
    ('schema_version: "1.0"\nprobes: [{select: 1, operation: event_value}]','yaml'),
    ('schema_version: "1.0"\nprobes: &a [*a]','yaml'),
    ('!!python/object/apply:os.system [echo unsafe]','yaml'),
    ('{"schema_version":"1.0","probes":[],}','json'),
])
def test_strict_config_rejects_malformed_inputs(text,format):
    from amsforge.probes.config import parse_probe_config
    result=parse_probe_config(text.encode(),format=format,source_path='probes.'+format)
    assert result.config is None and result.diagnostics
    assert result.diagnostics[0].source_location.start.line>=1


def test_config_rejects_non_utf8_and_deep_aliases():
    from amsforge.probes.config import parse_probe_config
    assert parse_probe_config(b'\xff',format='json',source_path='input').diagnostics
    content=('schema_version: "1.0"\nprobes: '+'['*140+'0'+']'*140).encode()
    assert parse_probe_config(content,format='yaml',source_path='deep').diagnostics
